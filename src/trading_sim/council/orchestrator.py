"""4-Stage Stock Council Orchestrator + v2.1 Parallel Counterfactual Lab & 3-Model Meta-Judges."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Sequence
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from trading_sim.council.config import (
    DEBATE_ROUNDS,
    HISTORY_DIR,
    JUDGE_SCOREBOARD_PATH,
    MAX_DEBATE_ROUNDS,
    META_JUDGE_MODELS,
    MIN_DEBATE_ROUNDS,
)
from trading_sim.council.data_fetcher import fetch_market_context
from trading_sim.council.evaluator import rebuild_judge_scoreboard_from_history
from trading_sim.council.llm_client import StructuredLLMClient
from trading_sim.council.prompts import (
    BASELINE_SINGLE_SYSTEM_PROMPT,
    INVESTOR_PERSONAS,
    RESEARCHER_SYSTEM_PROMPT,
    InvestorPersona,
    build_baseline_single_prompt,
    build_blind_vote_prompt,
    build_debate_prompt,
    build_final_vote_prompt,
    build_full_herd_debate_prompt,
    build_researcher_prompt,
)
from trading_sim.council.schemas import (
    AgentVote,
    AgentVoteOutput,
    BranchResult,
    DebateMessageOutput,
    DebateTurn,
    FactBriefing,
    MarketContext,
    MetaJudgePanelResult,
    ResearcherBriefingOutput,
    SessionRecord,
    VerdictChoice,
    VoteTally,
)
from trading_sim.council.storage import save_session
from trading_sim.council.strategy import build_strategy_ticket

from trading_sim.council.metrics import (  # noqa: F401  (re-exported)
    compute_anonymized_tally,
    compute_verdict,
    compute_vote_entropy,
    compute_opinion_shifts,
    compute_behavioral_metrics,
    BLIND_CANDIDATE_ALIASES,
    build_blind_peer_aliases,
    compute_ensemble_prob_up_5d,
    select_peer_winner,
    build_authoritative_briefing,
    _summarize_branch,
)

from trading_sim.council.meta_judges import MetaJudgePanelMixin, ProgressCallback

DataFetcherFn = Callable[[str], MarketContext]


class CouncilOrchestrator(MetaJudgePanelMixin):
    """Runs the 4-stage Stock Council pipeline + optional v2.1 Parallel Counterfactual Lab."""

    def __init__(
        self,
        llm_client: StructuredLLMClient,
        data_fetcher: DataFetcherFn = fetch_market_context,
        history_dir: Path = HISTORY_DIR,
        personas: Sequence[InvestorPersona] = INVESTOR_PERSONAS,
        judge_clients: dict[str, StructuredLLMClient] | None = None,
        scoreboard_path: Path = JUDGE_SCOREBOARD_PATH,
    ) -> None:
        self.llm_client = llm_client
        self.data_fetcher = data_fetcher
        self.history_dir = history_dir
        self.personas = tuple(personas)
        self.judge_clients = judge_clients or {}
        self.scoreboard_path = scoreboard_path

    def _notify(self, callback: ProgressCallback | None, stage: str, detail: str) -> None:
        if callback is not None:
            callback(stage, detail)

    async def _run_stage0_research(
        self,
        ticker: str,
        on_progress: ProgressCallback | None,
    ) -> tuple[MarketContext, FactBriefing]:
        self._notify(on_progress, "Stage 0", f"Fetching recent news & 7-day price change for {ticker}...")
        context = await asyncio.to_thread(self.data_fetcher, ticker)

        self._notify(
            on_progress,
            "Stage 0",
            f"Researcher Agent curating {len(context.news_items)} articles ({context.price_change_7d_pct:+.2f}% 7D move)...",
        )
        researcher_output = await self.llm_client.generate_structured(
            system_prompt=RESEARCHER_SYSTEM_PROMPT,
            user_prompt=build_researcher_prompt(context),
            response_schema=ResearcherBriefingOutput,
            temperature=0.2,
        )
        briefing = build_authoritative_briefing(context, researcher_output)
        return context, briefing

    async def _run_baseline_single(self, briefing: FactBriefing) -> BranchResult:
        result = await self.llm_client.generate_structured(
            system_prompt=BASELINE_SINGLE_SYSTEM_PROMPT,
            user_prompt=build_baseline_single_prompt(briefing),
            response_schema=AgentVoteOutput,
            temperature=0.3,
        )
        vote = AgentVote(
            agent_id="baseline_single",
            agent_name="Single-Agent Baseline",
            vote=result.vote,
            confidence=result.confidence,
            prob_up_5d=result.prob_up_5d,
            position_pct=result.position_pct,
            reasoning=result.reasoning,
        )
        return _summarize_branch(
            branch_id="baseline_single",
            branch_name="Branch A · Single-Agent Baseline",
            description="1 neutral analyst, zero debate, zero persona bias (control benchmark).",
            votes=[vote],
        )

    async def _cast_blind_vote(
        self,
        persona: InvestorPersona,
        briefing: FactBriefing,
    ) -> AgentVote:
        result = await self.llm_client.generate_structured(
            system_prompt=persona.system_prompt,
            user_prompt=build_blind_vote_prompt(briefing),
            response_schema=AgentVoteOutput,
            temperature=0.5,
        )
        return AgentVote(
            agent_id=persona.agent_id,
            agent_name=persona.name,
            vote=result.vote,
            confidence=result.confidence,
            prob_up_5d=result.prob_up_5d,
            position_pct=result.position_pct,
            reasoning=result.reasoning,
        )

    async def _run_stage1_blind_votes(
        self,
        briefing: FactBriefing,
        on_progress: ProgressCallback | None,
    ) -> tuple[list[AgentVote], VoteTally]:
        self._notify(
            on_progress,
            "Stage 1",
            f"Running {len(self.personas)} Investor Agents concurrently for blind votes...",
        )
        stage1_votes = list(
            await asyncio.gather(
                *(self._cast_blind_vote(persona, briefing) for persona in self.personas)
            )
        )
        anonymized_tally = compute_anonymized_tally(stage1_votes)
        return stage1_votes, anonymized_tally

    async def _run_stage2_debate(
        self,
        briefing: FactBriefing,
        anonymized_stage1_tally: VoteTally,
        own_stage1_by_id: dict[str, AgentVote],
        debate_rounds: int,
        on_progress: ProgressCallback | None,
    ) -> list[DebateTurn]:
        """Sequential Fog-of-War debate receiving FactBriefing + Anonymized Tally + own Stage 1 prior ONLY."""
        transcript: list[DebateTurn] = []
        turn_index = 0

        for round_number in range(1, debate_rounds + 1):
            for persona in self.personas:
                turn_index += 1
                self._notify(
                    on_progress,
                    "Stage 2",
                    f"[Fog-of-War] Round {round_number}/{debate_rounds} — {persona.name} speaking...",
                )
                prompt = build_debate_prompt(
                    briefing=briefing,
                    anonymized_tally=anonymized_stage1_tally,
                    transcript=transcript,
                    round_number=round_number,
                    total_rounds=debate_rounds,
                    own_stage1_vote=own_stage1_by_id.get(persona.agent_id),
                )
                reply = await self.llm_client.generate_structured(
                    system_prompt=persona.system_prompt,
                    user_prompt=prompt,
                    response_schema=DebateMessageOutput,
                    temperature=0.7,
                )
                transcript.append(
                    DebateTurn(
                        round_number=round_number,
                        turn_index=turn_index,
                        agent_id=persona.agent_id,
                        agent_name=persona.name,
                        message=reply.message,
                    )
                )

        return transcript

    async def _run_full_herd_branch(
        self,
        briefing: FactBriefing,
        stage1_votes: Sequence[AgentVote],
        own_stage1_by_id: dict[str, AgentVote],
        debate_rounds: int,
        on_progress: ProgressCallback | None,
    ) -> BranchResult:
        """Counterfactual Branch D: exposes all Stage 1 identities/votes to measure herding pressure."""
        transcript: list[DebateTurn] = []
        turn_index = 0

        for round_number in range(1, debate_rounds + 1):
            for persona in self.personas:
                turn_index += 1
                prompt = build_full_herd_debate_prompt(
                    briefing=briefing,
                    stage1_votes=stage1_votes,
                    transcript=transcript,
                    round_number=round_number,
                    total_rounds=debate_rounds,
                    own_stage1_vote=own_stage1_by_id.get(persona.agent_id),
                )
                reply = await self.llm_client.generate_structured(
                    system_prompt=persona.system_prompt,
                    user_prompt=prompt,
                    response_schema=DebateMessageOutput,
                    temperature=0.7,
                )
                transcript.append(
                    DebateTurn(
                        round_number=round_number,
                        turn_index=turn_index,
                        agent_id=persona.agent_id,
                        agent_name=persona.name,
                        message=reply.message,
                    )
                )

        self._notify(on_progress, "Lab Branch D", "Full-Herd branch casting secret final votes...")
        final_votes = list(
            await asyncio.gather(
                *(
                    self._cast_final_vote(persona, briefing, transcript, own_stage1_by_id.get(persona.agent_id))
                    for persona in self.personas
                )
            )
        )
        bm = compute_behavioral_metrics(stage1_votes, final_votes)
        return _summarize_branch(
            branch_id="full_herd",
            branch_name="Branch D · Full-Herd Council",
            description="All Stage 1 identities & votes exposed publicly before debate (social pressure test).",
            votes=final_votes,
            behavioral_metrics=bm,
            transcript=transcript,
        )

    async def _cast_final_vote(
        self,
        persona: InvestorPersona,
        briefing: FactBriefing,
        transcript: Sequence[DebateTurn],
        own_stage1_vote: AgentVote | None = None,
    ) -> AgentVote:
        result = await self.llm_client.generate_structured(
            system_prompt=persona.system_prompt,
            user_prompt=build_final_vote_prompt(briefing, transcript, own_stage1_vote=own_stage1_vote),
            response_schema=AgentVoteOutput,
            temperature=0.4,
        )
        return AgentVote(
            agent_id=persona.agent_id,
            agent_name=persona.name,
            vote=result.vote,
            confidence=result.confidence,
            prob_up_5d=result.prob_up_5d,
            position_pct=result.position_pct,
            reasoning=result.reasoning,
        )

    async def _run_stage3_final_votes(
        self,
        briefing: FactBriefing,
        transcript: Sequence[DebateTurn],
        own_stage1_by_id: dict[str, AgentVote],
        on_progress: ProgressCallback | None,
    ) -> tuple[list[AgentVote], VoteTally, VerdictChoice]:
        self._notify(
            on_progress,
            "Stage 3",
            f"Running {len(self.personas)} Investor Agents concurrently for secret final votes...",
        )
        stage3_votes = list(
            await asyncio.gather(
                *(
                    self._cast_final_vote(
                        persona,
                        briefing,
                        transcript,
                        own_stage1_vote=own_stage1_by_id.get(persona.agent_id),
                    )
                    for persona in self.personas
                )
            )
        )
        stage3_tally = compute_anonymized_tally(stage3_votes)
        verdict = compute_verdict(stage3_tally)
        return stage3_votes, stage3_tally, verdict

    async def run_simulation(
        self,
        ticker: str,
        *,
        debate_rounds: int = DEBATE_ROUNDS,
        enable_counterfactual_lab: bool = False,
        on_progress: ProgressCallback | None = None,
        save_to_disk: bool = True,
    ) -> SessionRecord:
        """Execute the 4-stage pipeline (+ optional v2.1 Parallel Lab & 3-Model Meta-Judges)."""
        if not (MIN_DEBATE_ROUNDS <= debate_rounds <= MAX_DEBATE_ROUNDS):
            raise ValueError(
                f"debate_rounds must be between {MIN_DEBATE_ROUNDS} and {MAX_DEBATE_ROUNDS} (got {debate_rounds})."
            )

        normalized_ticker = ticker.strip().upper()
        context, briefing = await self._run_stage0_research(normalized_ticker, on_progress)

        # Stage 1: Blind concurrent votes (+ Branch A single-agent baseline concurrently if Lab enabled).
        baseline_branch: BranchResult | None = None
        if enable_counterfactual_lab:
            (stage1_votes, stage1_tally), baseline_branch = await asyncio.gather(
                self._run_stage1_blind_votes(briefing, on_progress),
                self._run_baseline_single(briefing),
            )
        else:
            stage1_votes, stage1_tally = await self._run_stage1_blind_votes(briefing, on_progress)

        own_stage1_by_id = {v.agent_id: v for v in stage1_votes}

        # Stage 2 & 3: Fog-of-War Council (+ Full-Herd Branch D concurrently if Lab enabled).
        async def _run_fog_of_war_stages2_3() -> tuple[list[DebateTurn], list[AgentVote], VoteTally, VerdictChoice]:
            tr = await self._run_stage2_debate(
                briefing=briefing,
                anonymized_stage1_tally=stage1_tally,
                own_stage1_by_id=own_stage1_by_id,
                debate_rounds=debate_rounds,
                on_progress=on_progress,
            )
            s3_votes, s3_tally, verdict = await self._run_stage3_final_votes(
                briefing=briefing,
                transcript=tr,
                own_stage1_by_id=own_stage1_by_id,
                on_progress=on_progress,
            )
            return tr, s3_votes, s3_tally, verdict

        full_herd_branch: BranchResult | None = None
        if enable_counterfactual_lab:
            (transcript, stage3_votes, stage3_tally, final_verdict), full_herd_branch = await asyncio.gather(
                _run_fog_of_war_stages2_3(),
                self._run_full_herd_branch(
                    briefing=briefing,
                    stage1_votes=stage1_votes,
                    own_stage1_by_id=own_stage1_by_id,
                    debate_rounds=debate_rounds,
                    on_progress=on_progress,
                ),
            )
        else:
            transcript, stage3_votes, stage3_tally, final_verdict = await _run_fog_of_war_stages2_3()

        opinion_shifts = compute_opinion_shifts(stage1_votes, stage3_votes)
        behavioral_metrics = compute_behavioral_metrics(stage1_votes, stage3_votes)

        counterfactual_branches: list[BranchResult] = []
        if enable_counterfactual_lab:
            assert baseline_branch is not None and full_herd_branch is not None
            isolated_branch = _summarize_branch(
                branch_id="isolated_crowd",
                branch_name="Branch B · Isolated Crowd",
                description="5 agents voting independently in blind isolation (Wisdom of Crowds, zero debate).",
                votes=stage1_votes,
            )
            fog_branch = _summarize_branch(
                branch_id="fog_of_war",
                branch_name="Branch C · Fog-of-War Council",
                description="Debate sees anonymized Stage 1 tally ONLY (identities & reasons firewalled).",
                votes=stage3_votes,
                behavioral_metrics=behavioral_metrics,
                transcript=transcript,
            )
            counterfactual_branches = [
                baseline_branch,
                isolated_branch,
                fog_branch,
                full_herd_branch,
            ]

        session_id = uuid4().hex[:8]
        meta_judge_panel: MetaJudgePanelResult | None = None
        if enable_counterfactual_lab and self.judge_clients:
            meta_judge_panel = await self._run_stage4_meta_judges(
                briefing=briefing,
                branches=counterfactual_branches,
                on_progress=on_progress,
                session_seed=f"{context.ticker}:{session_id}",
            )

        strategy_ticket = build_strategy_ticket(
            briefing=briefing,
            stage3_votes=stage3_votes,
            final_verdict=final_verdict,
            behavioral_metrics=behavioral_metrics,
            meta_judge_panel=meta_judge_panel,
        )

        record = SessionRecord(
            schema_version="2.3",
            session_id=session_id,
            created_at_utc=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            ticker=context.ticker,
            model_name=self.llm_client.model_name,
            debate_rounds=debate_rounds,
            raw_news=context.news_items,
            fact_briefing=briefing,
            stage1_votes=stage1_votes,
            stage1_tally=stage1_tally,
            debate_transcript=transcript,
            stage3_votes=stage3_votes,
            stage3_tally=stage3_tally,
            final_verdict=final_verdict,
            opinion_shifts=opinion_shifts,
            behavioral_metrics=behavioral_metrics,
            counterfactual_branches=counterfactual_branches,
            meta_judge_panel=meta_judge_panel,
            strategy_ticket=strategy_ticket,
        )

        if save_to_disk:
            self._notify(on_progress, "Storage", "Saving session record to data/history/...")
            save_session(record, history_dir=self.history_dir)
            if meta_judge_panel is not None:
                default_models = tuple(c.model_name for c in self.judge_clients.values())
                if len(default_models) != 3:
                    default_models = META_JUDGE_MODELS
                rebuild_judge_scoreboard_from_history(
                    history_dir=self.history_dir,
                    scoreboard_path=self.scoreboard_path,
                    default_models=default_models,
                )

        self._notify(on_progress, "Complete", f"Final Verdict for {record.ticker}: {record.final_verdict}")
        return record

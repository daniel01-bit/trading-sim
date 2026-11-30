"""Stage 4: three blank meta-judges score the counterfactual branches, pick a peer, and a final judge decides."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Sequence

from trading_sim.council.config import (
    META_JUDGE_MODELS,
)
from trading_sim.council.evaluator import load_judge_scoreboard
from trading_sim.council.llm_client import StructuredLLMClient
from trading_sim.council.prompts import (
    META_JUDGE_BLANK_SYSTEM_PROMPT,
    build_final_judge_synthesis_prompt,
    build_meta_judge_shadow_prompt,
    build_peer_selection_prompt,
)
from trading_sim.council.schemas import (
    BranchResult,
    FactBriefing,
    MetaJudgeDecisionOutput,
    MetaJudgePanelResult,
    MetaJudgeShadowDecision,
    PeerSelectionVote,
    PeerSelectionVoteOutput,
)

from trading_sim.council.metrics import (
    build_blind_peer_aliases,
    compute_ensemble_prob_up_5d,
    select_peer_winner,
)

ProgressCallback = Callable[[str, str], None]


class MetaJudgePanelMixin:
    """Mixed into CouncilOrchestrator; expects self.judge_clients, self.scoreboard_path and self._notify."""

    async def _run_stage4_meta_judges(
        self,
        briefing: FactBriefing,
        branches: Sequence[BranchResult],
        on_progress: ProgressCallback | None,
        session_seed: str = "",
    ) -> MetaJudgePanelResult:
        """Option B (v2.2 De-Biased): Shadow (Steelman) -> Double-Blind Peer Select -> Final & Ensemble."""
        default_models = tuple(c.model_name for c in self.judge_clients.values())
        if len(default_models) != 3:
            default_models = META_JUDGE_MODELS
        scoreboard_obj = load_judge_scoreboard(self.scoreboard_path, default_models=default_models)
        scoreboard_snapshot = scoreboard_obj.judges
        seed_key = session_seed or f"{briefing.ticker}:{briefing.as_of_utc}"

        # Step 4A: Parallel Shadow Scoring across all 3 models (fault-tolerant per model).
        self._notify(
            on_progress,
            "Stage 4 · Meta-Judges",
            f"Running {len(self.judge_clients)} neutral Meta-Judges concurrently (Shadow Scoring)...",
        )

        async def _shadow_one(judge_id: str, client: StructuredLLMClient) -> MetaJudgeShadowDecision:
            try:
                out = await client.generate_structured(
                    system_prompt=META_JUDGE_BLANK_SYSTEM_PROMPT,
                    user_prompt=build_meta_judge_shadow_prompt(
                        briefing=briefing,
                        branches=branches,
                        scoreboard=scoreboard_snapshot,
                        own_judge_id=judge_id,
                    ),
                    response_schema=MetaJudgeDecisionOutput,
                    temperature=0.2,
                )
                return MetaJudgeShadowDecision(
                    judge_id=judge_id,
                    model_name=client.model_name,
                    status="OK",
                    verdict=out.verdict,
                    confidence=out.confidence,
                    prob_up_5d=out.prob_up_5d,
                    position_pct=out.position_pct,
                    minority_counterpoint=out.minority_counterpoint.strip(),
                    reasoning=out.reasoning,
                )
            except Exception as exc:
                return MetaJudgeShadowDecision(
                    judge_id=judge_id,
                    model_name=client.model_name,
                    status="UNAVAILABLE",
                    error=str(exc)[:240],
                )

        shadow_decisions = list(
            await asyncio.gather(
                *(_shadow_one(jid, client) for jid, client in sorted(self.judge_clients.items()))
            )
        )
        ok_shadows = [d for d in shadow_decisions if d.status == "OK"]
        ensemble_prob = compute_ensemble_prob_up_5d(ok_shadows, scoreboard_snapshot)

        # Step 4B: Double-Blind Peer Selection (per-voter shuffled blind aliases, model names stripped).
        peer_votes: list[PeerSelectionVote] = []
        peer_blind_aliases: dict[str, dict[str, str]] = {}
        if len(ok_shadows) >= 2:
            self._notify(
                on_progress,
                "Stage 4 · Peer Selection",
                f"{len(ok_shadows)} Meta-Judges voting double-blind on Final Judge (anti-self-vote)...",
            )

            async def _peer_vote_one(shadow: MetaJudgeShadowDecision) -> PeerSelectionVote:
                client = self.judge_clients[shadow.judge_id]
                blind_pairs, alias_to_jid = build_blind_peer_aliases(
                    shadow.judge_id, ok_shadows, seed_key
                )
                peer_blind_aliases[shadow.judge_id] = alias_to_jid
                try:
                    vote_out = await client.generate_structured(
                        system_prompt=META_JUDGE_BLANK_SYSTEM_PROMPT,
                        user_prompt=build_peer_selection_prompt(
                            briefing=briefing,
                            voter_judge_id=shadow.judge_id,
                            shadow_decisions=shadow_decisions,
                            scoreboard=scoreboard_snapshot,
                            blind_candidates=blind_pairs,
                        ),
                        response_schema=PeerSelectionVoteOutput,
                        temperature=0.1,
                    )
                    raw_pick = vote_out.selected_judge_id.strip()
                    # Map blind alias back to real judge_id (also tolerate direct judge_id in mocks).
                    resolved_pick = alias_to_jid.get(raw_pick, raw_pick)
                    if resolved_pick == raw_pick:
                        for alias, real_jid in alias_to_jid.items():
                            if alias.lower() in raw_pick.lower():
                                resolved_pick = real_jid
                                break
                    return PeerSelectionVote(
                        voter_judge_id=shadow.judge_id,
                        voter_model_name=client.model_name,
                        selected_judge_id=resolved_pick,
                        reasoning=vote_out.reasoning.strip(),
                        status="OK",
                    )
                except Exception as exc:
                    return PeerSelectionVote(
                        voter_judge_id=shadow.judge_id,
                        voter_model_name=client.model_name,
                        selected_judge_id="",
                        reasoning="",
                        status="UNAVAILABLE",
                        error=str(exc)[:240],
                    )

            peer_votes = list(await asyncio.gather(*(_peer_vote_one(s) for s in ok_shadows)))

        winner_id, tie_used, tie_reason = select_peer_winner(
            peer_votes=peer_votes,
            shadow_decisions=shadow_decisions,
            scoreboard=scoreboard_snapshot,
            seed_key=seed_key,
        )

        # Step 4C: Selected Final Judge executes final synthesis (model names redacted).
        final_decision: MetaJudgeShadowDecision | None = None
        selected_model_name: str | None = None
        if winner_id is not None and winner_id in self.judge_clients:
            winner_client = self.judge_clients[winner_id]
            selected_model_name = winner_client.model_name
            self._notify(
                on_progress,
                "Stage 4 · Final Judge",
                f"{winner_id} ({selected_model_name}) issuing definitive Final Meta Verdict...",
            )
            try:
                final_out = await winner_client.generate_structured(
                    system_prompt=META_JUDGE_BLANK_SYSTEM_PROMPT,
                    user_prompt=build_final_judge_synthesis_prompt(
                        briefing=briefing,
                        branches=branches,
                        selected_judge_id=winner_id,
                        shadow_decisions=shadow_decisions,
                        scoreboard=scoreboard_snapshot,
                    ),
                    response_schema=MetaJudgeDecisionOutput,
                    temperature=0.2,
                )
                final_decision = MetaJudgeShadowDecision(
                    judge_id=winner_id,
                    model_name=selected_model_name,
                    status="OK",
                    verdict=final_out.verdict,
                    confidence=final_out.confidence,
                    prob_up_5d=final_out.prob_up_5d,
                    position_pct=final_out.position_pct,
                    minority_counterpoint=final_out.minority_counterpoint.strip(),
                    reasoning=final_out.reasoning,
                )
            except Exception as exc:
                fallback = next((s for s in ok_shadows if s.judge_id == winner_id), None)
                if fallback is not None:
                    final_decision = fallback.model_copy(
                        update={"error": f"Synthesis fallback to shadow decision ({exc})"}
                    )

        return MetaJudgePanelResult(
            shadow_decisions=shadow_decisions,
            peer_votes=peer_votes,
            peer_blind_aliases=peer_blind_aliases,
            selected_final_judge_id=winner_id,
            selected_final_model_name=selected_model_name,
            tie_breaker_used=tie_used,
            tie_breaker_reason=tie_reason,
            final_decision=final_decision,
            ensemble_prob_up_5d=ensemble_prob,
            scoreboard_snapshot=scoreboard_snapshot,
        )

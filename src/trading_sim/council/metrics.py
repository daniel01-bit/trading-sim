"""Pure council metrics: tallies, verdicts, behavioural metrics, peer selection, briefing binding."""

from __future__ import annotations

import hashlib
import math
import random
from collections import Counter
from collections.abc import Callable, Sequence

from trading_sim.council.schemas import (
    AgentVote,
    BehavioralMetrics,
    BranchResult,
    DebateTurn,
    FactBriefing,
    JudgeTrackRecord,
    MarketContext,
    MetaJudgeShadowDecision,
    OpinionShift,
    PeerSelectionVote,
    ResearcherBriefingOutput,
    VerdictChoice,
    VoteTally,
)

ProgressCallback = Callable[[str, str], None]


def compute_anonymized_tally(votes: Sequence[AgentVote]) -> VoteTally:
    """Strip all agent identities and reasoning, leaving ONLY aggregate BUY/HOLD/SELL counts."""
    counts = {"BUY": 0, "HOLD": 0, "SELL": 0}
    for item in votes:
        counts[item.vote] += 1
    return VoteTally(**counts)


def compute_verdict(tally: VoteTally) -> VerdictChoice:
    """Return majority vote, or 'HOLD (Split Decision)' whenever the top count is tied."""
    scores: list[tuple[VerdictChoice, int]] = [
        ("BUY", tally.BUY),
        ("HOLD", tally.HOLD),
        ("SELL", tally.SELL),
    ]
    max_votes = max(count for _, count in scores)
    if max_votes == 0:
        return "HOLD (Split Decision)"

    leaders = [label for label, count in scores if count == max_votes]
    if len(leaders) != 1:
        return "HOLD (Split Decision)"
    return leaders[0]


def compute_vote_entropy(tally: VoteTally) -> float:
    """Compute Shannon entropy (bits) of the vote distribution (0.0 = unanimous, ~1.585 = max split)."""
    total = tally.total()
    if total <= 0:
        return 0.0
    entropy = 0.0
    for count in (tally.BUY, tally.HOLD, tally.SELL):
        if count > 0:
            p = count / total
            entropy -= p * math.log2(p)
    return round(entropy, 4)


def compute_opinion_shifts(
    stage1_votes: Sequence[AgentVote],
    stage3_votes: Sequence[AgentVote],
) -> list[OpinionShift]:
    """Compare each agent's Stage 1 blind vote against their Stage 3 final vote."""
    stage3_by_id = {vote.agent_id: vote for vote in stage3_votes}
    shifts: list[OpinionShift] = []
    for s1 in stage1_votes:
        s3 = stage3_by_id[s1.agent_id]
        shifts.append(
            OpinionShift(
                agent_id=s1.agent_id,
                agent_name=s1.agent_name,
                stage1_vote=s1.vote,
                stage1_confidence=s1.confidence,
                stage1_prob_up_5d=s1.prob_up_5d,
                stage3_vote=s3.vote,
                stage3_confidence=s3.confidence,
                stage3_prob_up_5d=s3.prob_up_5d,
                changed_vote=s1.vote != s3.vote,
                confidence_delta=s3.confidence - s1.confidence,
                prob_delta=s3.prob_up_5d - s1.prob_up_5d,
            )
        )
    return shifts


def compute_behavioral_metrics(
    stage1_votes: Sequence[AgentVote],
    stage3_votes: Sequence[AgentVote],
) -> BehavioralMetrics:
    """Compute quantitative behavioral metrics comparing Stage 1 priors vs. Stage 3 posteriors."""
    n = len(stage1_votes)
    if n == 0:
        return BehavioralMetrics(
            opinion_shift_rate=0.0,
            herding_rate=0.0,
            confidence_polarization=0.0,
            stage1_entropy=0.0,
            stage3_entropy=0.0,
            mean_prob_up_5d_stage1=50.0,
            mean_prob_up_5d_stage3=50.0,
            mean_position_pct_stage1=0.0,
            mean_position_pct_stage3=0.0,
        )

    s1_tally = compute_anonymized_tally(stage1_votes)
    s3_tally = compute_anonymized_tally(stage3_votes)
    shifts = compute_opinion_shifts(stage1_votes, stage3_votes)

    shift_rate = round(sum(1 for sh in shifts if sh.changed_vote) / n, 4)
    conf_polarization = round(sum(sh.confidence_delta for sh in shifts) / n, 2)

    # Herding rate: among agents NOT voting with the unique Stage 1 leader, how many moved TO that leader?
    s1_leader = compute_verdict(s1_tally)
    herding_rate = 0.0
    if s1_leader in ("BUY", "HOLD", "SELL"):
        non_leader = [sh for sh in shifts if sh.stage1_vote != s1_leader]
        if non_leader:
            moved_to_leader = sum(1 for sh in non_leader if sh.stage3_vote == s1_leader)
            herding_rate = round(moved_to_leader / len(non_leader), 4)

    return BehavioralMetrics(
        opinion_shift_rate=shift_rate,
        herding_rate=herding_rate,
        confidence_polarization=conf_polarization,
        stage1_entropy=compute_vote_entropy(s1_tally),
        stage3_entropy=compute_vote_entropy(s3_tally),
        mean_prob_up_5d_stage1=round(sum(v.prob_up_5d for v in stage1_votes) / n, 1),
        mean_prob_up_5d_stage3=round(sum(v.prob_up_5d for v in stage3_votes) / n, 1),
        mean_position_pct_stage1=round(sum(v.position_pct for v in stage1_votes) / n, 1),
        mean_position_pct_stage3=round(sum(v.position_pct for v in stage3_votes) / n, 1),
    )


BLIND_CANDIDATE_ALIASES: tuple[str, ...] = (
    "Candidate Alpha",
    "Candidate Beta",
    "Candidate Gamma",
    "Candidate Delta",
)


def build_blind_peer_aliases(
    voter_judge_id: str,
    ok_shadows: Sequence[MetaJudgeShadowDecision],
    seed_key: str,
) -> tuple[list[tuple[str, MetaJudgeShadowDecision]], dict[str, str]]:
    """Deterministically permute eligible peers into blind aliases per voter to eliminate order/label bias."""
    eligible = [d for d in ok_shadows if d.judge_id != voter_judge_id]
    digest = hashlib.sha256(f"{seed_key}:{voter_judge_id}".encode("utf-8")).digest()
    rng = random.Random(int.from_bytes(digest[:8], "big"))
    shuffled = list(eligible)
    rng.shuffle(shuffled)
    pairs = [(BLIND_CANDIDATE_ALIASES[idx], item) for idx, item in enumerate(shuffled)]
    alias_to_jid = {alias: item.judge_id for alias, item in pairs}
    return pairs, alias_to_jid


def compute_ensemble_prob_up_5d(
    ok_shadows: Sequence[MetaJudgeShadowDecision],
    scoreboard: dict[str, JudgeTrackRecord],
) -> float | None:
    """Compute inverse shrunk-Brier weighted 5D probability across all OK Meta-Judges."""
    valid = [d for d in ok_shadows if d.prob_up_5d is not None]
    if not valid:
        return None
    weighted_sum = 0.0
    total_weight = 0.0
    for d in valid:
        rec = scoreboard.get(d.judge_id)
        brier = rec.shrunk_brier_5d if (rec and rec.shrunk_brier_5d is not None) else 0.25
        weight = 1.0 / max(0.05, brier)
        weighted_sum += weight * float(d.prob_up_5d)
        total_weight += weight
    return round(weighted_sum / total_weight, 1) if total_weight > 0 else None


def select_peer_winner(
    peer_votes: Sequence[PeerSelectionVote],
    shadow_decisions: Sequence[MetaJudgeShadowDecision],
    scoreboard: dict[str, JudgeTrackRecord],
    *,
    seed_key: str = "",
) -> tuple[str | None, bool, str | None]:
    """Resolve peer selection winner with anti-self-vote, shrunk-Brier ranking, and unbiased cold-start rotation."""
    available_ids = [d.judge_id for d in shadow_decisions if d.status == "OK"]
    if not available_ids:
        return None, False, "No Meta-Judges available."
    if len(available_ids) == 1:
        return available_ids[0], True, "Only one Meta-Judge model responded; selected automatically."

    valid_counts: Counter[str] = Counter()
    for pv in peer_votes:
        if pv.status != "OK":
            continue
        if pv.selected_judge_id == pv.voter_judge_id:
            continue
        if pv.selected_judge_id in available_ids:
            valid_counts[pv.selected_judge_id] += 1

    if valid_counts:
        max_votes = max(valid_counts.values())
        leaders = [jid for jid, cnt in valid_counts.items() if cnt == max_votes]
        if len(leaders) == 1:
            return leaders[0], False, None
        candidates = leaders
        tie_reason = f"Peer vote tied ({max_votes} each among {', '.join(sorted(leaders))})"
    else:
        candidates = available_ids
        tie_reason = "No valid non-self peer votes cast"

    # Check if we have real Brier track records to break ties empirically; otherwise use unbiased session-seeded rotation.
    has_brier = any(
        scoreboard.get(jid) is not None
        and (scoreboard[jid].avg_brier_5d is not None or scoreboard[jid].evaluated_runs >= 10)
        for jid in candidates
    )

    if has_brier:
        def _rank_key(jid: str) -> tuple[float, float, str]:
            rec = scoreboard.get(jid)
            if rec is None:
                return (9.999, 1.0, jid)
            brier = rec.shrunk_brier_5d if rec.shrunk_brier_5d is not None else (rec.avg_brier_5d if rec.avg_brier_5d is not None else 9.999)
            wr = rec.shrunk_win_rate if rec.shrunk_win_rate is not None else (rec.win_rate if rec.win_rate is not None else 0.0)
            return (brier, -wr, jid)

        winner = min(candidates, key=_rank_key)
        rec = scoreboard.get(winner)
        b_val = rec.shrunk_brier_5d if (rec and rec.shrunk_brier_5d is not None) else (rec.avg_brier_5d if rec else None)
        metric_note = f"best historical Brier={b_val:.3f}" if b_val is not None else "empirical rank"
        return winner, True, f"{tie_reason}; resolved via {metric_note}."

    # Cold-start unbiased tie-breaker: deterministic session-seeded rotation (never hardcoded to judge_1).
    sorted_cands = sorted(candidates)
    if seed_key:
        digest = hashlib.sha256(seed_key.encode("utf-8")).digest()
        idx = int.from_bytes(digest[:4], "big") % len(sorted_cands)
        winner = sorted_cands[idx]
        return winner, True, f"{tie_reason}; resolved via unbiased cold-start rotation."
    winner = sorted_cands[0]
    return winner, True, f"{tie_reason}; resolved via cold-start deterministic order."


def build_authoritative_briefing(
    context: MarketContext,
    researcher_output: ResearcherBriefingOutput,
) -> FactBriefing:
    """Bind LLM-curated facts to deterministic market numbers so price math can never drift."""
    return FactBriefing(
        ticker=context.ticker,
        company_name=context.company_name,
        as_of_utc=context.fetched_at_utc,
        price_start_7d=context.price_start_7d,
        price_start_date=context.price_start_date,
        price_end=context.price_end,
        price_end_date=context.price_end_date,
        price_change_7d_pct=context.price_change_7d_pct,
        executive_summary=researcher_output.executive_summary.strip(),
        verified_facts=[item.strip() for item in researcher_output.verified_facts if item.strip()],
        key_catalysts=[item.strip() for item in researcher_output.key_catalysts if item.strip()],
        key_risks=[item.strip() for item in researcher_output.key_risks if item.strip()],
        discarded_noise_count=min(researcher_output.discarded_noise_count, len(context.news_items)),
        news_items_reviewed=len(context.news_items),
        evidence_quality_score=context.evidence_quality_score,
        tier_counts=dict(context.tier_counts),
        dropped_tier4_count=context.dropped_tier4_count,
        data_warning=context.data_warning,
    )


def _summarize_branch(
    *,
    branch_id: str,
    branch_name: str,
    description: str,
    votes: Sequence[AgentVote],
    behavioral_metrics: BehavioralMetrics | None = None,
    transcript: Sequence[DebateTurn] = (),
) -> BranchResult:
    tally = compute_anonymized_tally(votes)
    n = len(votes) or 1
    return BranchResult(
        branch_id=branch_id,
        branch_name=branch_name,
        description=description,
        verdict=compute_verdict(tally),
        tally=tally,
        mean_prob_up_5d=round(sum(v.prob_up_5d for v in votes) / n, 1),
        mean_confidence=round(sum(v.confidence for v in votes) / n, 2),
        mean_position_pct=round(sum(v.position_pct for v in votes) / n, 1),
        behavioral_metrics=behavioral_metrics,
        votes=list(votes),
        debate_transcript=list(transcript),
    )

"""The access workflow graph (Google ADK 2 Workflow).

    START -> receive_request -> extractor (LLM) -> validate_request
        validate_request --ask-->          ask_hr (RequestInput) -> extractor   (loop until valid)
        validate_request --retry-->        extractor                           (empty model output)
        validate_request --admissao-->     apply_policy -> fan-out:
                                               provision_email | provision_github | provision_chat |
                                               provision_cloud | approval_gate (RequestInput)
                                           -> join_admission -> finalize
        validate_request --desligamento--> fan-out: revoke_email | revoke_github | revoke_chat | revoke_cloud
                                           -> join_offboarding -> finalize

Branches started by the same fan-out run concurrently (Guarantee 4); a branch
paused on RequestInput does not stop its siblings (Guarantee 2).
"""

from __future__ import annotations

from google.adk.agents import LlmAgent
from google.adk.workflow import FunctionNode, JoinNode, RetryConfig, Workflow

from access_pipeline.workflow import nodes

WORKFLOW_NAME = "access_pipeline"


def build_workflow(extractor: LlmAgent, *, extractor_attempts: int = 5) -> Workflow:
    extractor.retry_config = RetryConfig(max_attempts=extractor_attempts, initial_delay=2.0, max_delay=30.0)

    receive = FunctionNode(func=nodes.receive_request)
    validate = FunctionNode(func=nodes.validate_request)
    apply_policy = FunctionNode(func=nodes.apply_policy)
    provision = tuple(
        FunctionNode(func=f) for f in (nodes.provision_email, nodes.provision_github, nodes.provision_chat, nodes.provision_cloud)
    )
    revoke = tuple(FunctionNode(func=f) for f in (nodes.revoke_email, nodes.revoke_github, nodes.revoke_chat, nodes.revoke_cloud))
    join_admission = JoinNode(name="join_admission")
    join_offboarding = JoinNode(name="join_offboarding")
    finalize = FunctionNode(func=nodes.finalize)

    admission_branches = (*provision, nodes.approval_gate)
    return Workflow(
        name=WORKFLOW_NAME,
        edges=[
            ("START", receive, extractor, validate),
            (
                validate,
                {
                    nodes.ROUTE_ASK: nodes.ask_hr,
                    nodes.ROUTE_RETRY: extractor,
                    nodes.ROUTE_ADMISSION: apply_policy,
                    nodes.ROUTE_OFFBOARDING: revoke,
                },
            ),
            (nodes.ask_hr, extractor),
            (apply_policy, admission_branches),
            (admission_branches, join_admission, finalize),
            (revoke, join_offboarding, finalize),
        ],
    )

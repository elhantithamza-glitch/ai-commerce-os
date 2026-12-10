# Instinct AI — Black-Box Reverse Engineering Dossier

**Status:** Initial research dossier  
**Date:** 2026-12-10  
**Scope:** Publicly observable product behavior and an independent, compatible implementation plan. This is not a claim of access to Instinct's private source code, infrastructure, prompts, models, or internal data.

## 1. Evidence levels

This dossier separates:
- **Observed in public product descriptions / public reporting:** capabilities and user-facing workflows described publicly.
- **Verified in this repository:** current AI Commerce OS files and implementation state inspected on the `main` branch.
- **Engineering hypothesis:** a plausible architecture that could produce the observed behavior; not confirmed as Instinct's actual stack.

Do not treat an inferred component or vendor as a confirmed Instinct implementation detail.

## 2. Product behavior to reproduce independently

The public product positioning describes a personal agent that can accept natural-language requests, use connected services and browser/computer interactions, work on tasks asynchronously, and report completion or blockers. Candidate benchmark workflows:

1. Find options for a trip and prepare a booking for user approval.
2. Compare products and prepare a purchase for user approval.
3. Organize calendar/email tasks using explicitly granted permissions.
4. Complete a multi-step website workflow and report evidence of completion.
5. Recover safely from a timeout, login challenge, changed page, or unavailable service.

These are benchmark targets, not guarantees that every workflow is available to every Instinct user.

## 3. Black-box system model (hypothesis)

```text
User channel (chat / voice / messaging)
              |
        Input gateway
              |
  Identity, permissions, user context
              |
       Intent interpreter
              |
       Task planner / state graph
              |
       Agent and tool router
       /        |         \
  API tools  Browser   Computer UI
       \        |         /
        Execution sandbox
              |
   Independent verification
              |
   Audit log + user notification
              |
       Memory update (policy-gated)
```

Likely logical components for an independently built system:
- Channel gateway and conversation state.
- User identity, connected-account registry, and scoped credentials.
- Planner with explicit task states and resumable checkpoints.
- Tool registry with typed input/output contracts.
- API-first integrations; browser automation only where no stable API exists.
- Isolated execution workers with timeouts and resource limits.
- Independent verification and idempotency controls.
- Approval service for financial, legal, destructive, or externally visible actions.
- Audit trail and user-facing evidence.

The diagram is a proposed model, not a recovered Instinct architecture.

## 4. Current AI Commerce OS repository audit

Repository: `elhantithamza-glitch/ai-commerce-os`  
Default branch: `main`  
Visibility: public  
Language/runtime declared: Python 3.11+  
Package version: `0.1.0`

Verified files inspected:
- `README.md`
- `pyproject.toml`
- `.env.example`
- `app/integrations/ebay/config.py`
- `app/integrations/ebay/token.py`
- `tests/test_ebay_token.py`

### Verified current state

- The README describes a modular commerce operations platform and an initial eBay hybrid sourcing scope.
- The README explicitly excludes retail-arbitrage dropshipping.
- The README says the live eBay seller account is not connected.
- Production OAuth credentials, callback registration, database persistence, permission review, and end-to-end tests are listed as prerequisites.
- The project declares Python 3.11+, setuptools, pytest and Ruff; no runtime dependencies are declared in `pyproject.toml`.
- `.env.example` contains blank eBay OAuth settings and `DATABASE_URL`; no live secrets are present in that example.
- eBay configuration validates sandbox/production environment and requires client ID, client secret, redirect URI, and scopes.
- eBay token helpers implement authorization-code exchange and refresh-token exchange, with a 15-second default timeout and sanitized error messages.
- Tests cover the authorization-code request, refresh-token request, invalid inputs, and fail-closed behavior when configuration is incomplete.
- The latest inspected commit narrows exception handling in the eBay token request helper.

### Gap assessment (based only on files inspected)

The repository is an early commerce integration foundation, not yet an Instinct-like personal agent. The inspected files do not establish the existence of:
- a general-purpose agent planner or orchestration runtime;
- persistent conversation/task memory;
- a connected-account permission service;
- browser/computer execution workers;
- resumable asynchronous task scheduling;
- independent action verification;
- a user approval workflow implementation;
- a production database layer or end-to-end deployment.

The README mentions intended core, services, audit, and approval areas; those claims should be verified against the complete repository tree before treating them as implemented.

## 5. Proposed build architecture for AI Future OS

### Phase A — Agent foundation
1. Define typed Task, Step, Tool, Approval, Evidence, and ExecutionResult models.
2. Add a state-machine planner with persisted checkpoints.
3. Implement a tool registry and strict JSON schemas.
4. Add task cancellation, retries, timeouts, and idempotency keys.
5. Keep model selection behind a provider interface.

### Phase B — Safe execution
1. Prefer official APIs over browser automation.
2. Run browser/computer tasks in isolated, disposable workers.
3. Treat web pages, emails, documents, and tool outputs as untrusted data.
4. Require approval before purchases, payments, refunds, publishing, sending messages, account changes, or deletion.
5. Verify actions independently and retain evidence without storing unnecessary personal data.

### Phase C — Memory and integrations
1. Separate profile preferences, conversation summaries, task state, and connected-account tokens.
2. Encrypt secrets and use least-privilege scopes.
3. Start with eBay sandbox integration and read-only commerce insights.
4. Add Shopify, Etsy, and other channels only after each API's access and policy requirements are verified.

### Phase D — Product interface
1. Dashboard for task queue, approvals, activity, and audit evidence.
2. Chat interface for natural-language instructions.
3. Notifications for completed tasks, approvals, and blockers.
4. Tenant isolation before offering a multi-customer SaaS.

## 6. Initial acceptance tests

- No external side effect occurs without the required approval.
- Replaying a task cannot duplicate a purchase, listing, refund, or message.
- Every action has actor, timestamp, task ID, approval reference, and result.
- A failed or uncertain verification is reported as uncertain, never as success.
- A worker restart resumes from a safe checkpoint or stops for review.
- Secrets never appear in logs, error messages, repository files, or model-visible traces.
- Prompt injection in page/email content cannot override system policy or user permissions.

## 7. Immediate next steps

1. Complete a full repository tree and source audit.
2. Verify the existing approval and audit primitives before adding duplicates.
3. Run the current unit test and Ruff suites in a controlled environment.
4. Create a separate implementation branch for the Agent Core.
5. Add the smallest vertical slice: chat request -> plan -> approval -> sandbox tool -> verification -> audit record.

## 8. Boundaries

This work is an independent implementation based on public behavior and ordinary software engineering. It does not involve obtaining private source code, credentials, prompts, internal endpoints, proprietary datasets, or bypassing access controls. Any testing of Instinct itself must use an account and features the user is authorized to access, and must respect its terms and privacy controls.

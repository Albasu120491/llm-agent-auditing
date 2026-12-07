# Related work and methods review: constraint-local proof and evidence-sufficient agent auditing

**Date:** 2026-11-26  
**Scope:** targeted primary-source review for the current Alba proof-aware agent-auditing work. Primary arXiv/conference pages and, where needed, their full HTML papers were checked directly. This is not an exhaustive systematic review or a reproduction of other authors' artifacts. Recent preprints and workshop papers are identified as such and are not treated as established consensus. Nothing here predicts or claims ICML acceptance.

## 1. Ten directly relevant primary references

The contribution statements below are limited to what the linked primary sources report. The final column states the distinction needed in our paper, not a claim that the cited authors evaluated our system.

| # | Primary reference and status | Verified contribution | Relevance and boundary for Alba |
|---|---|---|---|
| 1 | **Behera & Payal, “Post-Audit Mirage: Identifiability Limits of Offline Agent Verification.”** [arXiv:2610.31130](https://arxiv.org/abs/2610.31130), NeurIPS 2026 *Who Verifies the Agents?* workshop. | The paper constructs matched safe/harmful agent lifecycles with byte-identical public records and opposite isolated deployment truth, proves deterministic and randomized audit-view non-identifiability with an error–abstention bound, and studies when fresh monitoring can restore identification. | This is a direct predecessor for paired-world impossibility certificates; Alba cannot claim to originate agent-audit non-identifiability, but can study **persistent, per-constraint record projections and field-group sufficiency across a declared world class**, rather than only a matched audit interface. |
| 2 | **V et al., “Procedure without Judgment: What Small Language Models Learn under an Exact Verifier.”** [arXiv:2611.21529](https://arxiv.org/abs/2611.21529), 2026 preprint. | For one request under an executable policy, the paper defines a sufficient reason by invariance over all completions, distinguishes inclusion-minimal sufficient reasons from minimum-cardinality ones, and supplies exact enumeration and deletion procedures for evaluating learned explainers. | This directly anticipates the minimal-versus-smallest distinction; Alba's narrower difference is a **record scheme quantified over a declared set of execution worlds**, with independently grounded constraint truth, cross-event provenance groups, and record-byte costs, not a single-request explanation under a known policy. |
| 3 | **Feng et al., “The Missing Complement: State-Conditioned Minimal Sufficient Evidence for Coding Agents.”** [arXiv:2609.20050](https://arxiv.org/abs/2609.20050), v3, 2026 preprint. | SERBench uses source-grounded, human-produced and model-reviewed evidence requirements for 500 held-out coding-agent states from 45 repositories, and MSS-Complement learns to recover a compact set satisfying all annotated decision needs rather than independently ranking similar passages. | This is the closest coding-agent use of the same terminology, but its sufficiency is operational and decision-local, and a returned set need not be provably minimal; Alba must not equate annotated evidence-set recovery with executable proof obligations, environment-grounded C/V truth, or global minimality. |
| 4 | **Wang, “Proof-Carrying Agent Actions: Model-Agnostic Runtime Governance for Heterogeneous Agent Systems.”** [arXiv:2606.04104](https://arxiv.org/abs/2606.04104), 2026 preprint. | PCAA binds normalized action envelopes, runtime and approval receipts, replay state, integrity references, destination visibility, and account provenance across pre-action admission, action opening, assumption capture, approval, and outcome closure, with an implementation evaluated on 96 traces from four runtime families. | Proof-carrying actions and replayable certificates are therefore not new as general concepts; PCAA's certificate-path closure and replay consistency do not themselves prove complete capture of actual side effects, correct policy semantics, or global soundness, leaving room for Alba's explicit per-constraint evidence-sufficiency analysis. |
| 5 | **Hu et al., “Actions with Receipts: Jointly Binding Claims, Evidence, and Execution for Replayable Tool-Agent Auditing.”** [arXiv:2610.00327](https://arxiv.org/abs/2610.00327), v2, 2026 preprint. | The paper introduces a deterministic receipt contract binding an emitted claim to quoted source spans, source version/access state, and an ordered execution prefix, and evaluates substitution detection, persisted-object replay, and execution-rerun consistency separately from semantic support. | Its “minimal auditable unit” is a receipt schema/binding unit, not an inclusion-minimal semantically sufficient record; its trusted runner/logger and post-hoc digest also do not authenticate every observation or prove that unlogged side effects did not occur. |
| 6 | **Sheshanarayana & Goli, “Do Verifier Judgments Survive Abstraction? Measuring Verification Transport for LLM Agent Evaluation.”** [arXiv:2611.18471](https://arxiv.org/abs/2611.18471), NeurIPS 2026 *Who Verifies the Agents?* workshop. | Across matched native, abstracted, and provenance-restored views of frozen executions, the paper measures verifier transport over four benchmarks and seven verifier backbones, finding about 31% macro/delegation transport failure and 85.5% recovery after exact provenance restoration while showing that low instability can merely reflect abstention. | This motivates native/abstraction/restoration tests and separate wrong-verdict, no-verdict, and coverage metrics; it does **not** prove verifier soundness or turn fixed benchmark labels into independently validated human/environment gold. |
| 7 | **Jimenez et al., “SWE-bench: Can Language Models Resolve Real-World GitHub Issues?”** [arXiv:2310.06770](https://arxiv.org/abs/2310.06770), ICLR 2024. | SWE-bench constructs 2,294 issue-resolution tasks from real GitHub PRs in 12 Python repositories and evaluates submitted patches post hoc using FAIL_TO_PASS and PASS_TO_PASS repository tests rather than requiring patch identity with the reference solution. | Harness resolution is not evidence that the agent itself ran a test after its last modification and before submission; Alba's operational test-verification constraint concerns trajectory timing and real execution, including failed test runs, and must keep official `resolved` as a separate descriptive variable. |
| 8 | **Geifman & El-Yaniv, “Selective Classification for Deep Neural Networks.”** [arXiv:1705.08500](https://arxiv.org/abs/1705.08500), 2017 primary arXiv version. | The paper formalizes coverage and selective risk, derives a high-probability risk-target procedure for thresholding a confidence score from a fixed trained classifier under an i.i.d. sampling model, and evaluates the resulting risk–coverage trade-off. | Selective prediction supplies the standard risk–coverage vocabulary, but a distribution-level risk guarantee is not a per-world proof that a particular accepted C/V decision follows from sufficient evidence. |
| 9 | **Chen, Zaharia & Zou, “FrugalGPT: How to Use Large Language Models While Reducing Cost and Improving Performance.”** [arXiv:2305.05176](https://arxiv.org/abs/2305.05176), 2023 primary arXiv version. | FrugalGPT trains a query-and-answer reliability scorer and learns model orderings and thresholds that accept an answer or escalate to another LLM so as to optimize expected task reward under an API-cost budget. | This is a canonical learned cascade baseline; Alba's proposed router instead uses public proof validity/status and frozen fallback rules, so “gold-free” can only mean **no outcome label is read at generation or routing time**, not that no supervision was used anywhere or that fallback decisions are certified. |
| 10 | **Pona et al., “Calibrate-Then-Delegate: Safety Monitoring with Risk and Budget Guarantees via Model Cascades.”** [arXiv:2604.14251](https://arxiv.org/abs/2604.14251), v2, 2026 preprint. | CTD learns a delegation-value probe and uses labeled held-out splits with a predetermined multiple-testing sequence to certify either population-level budget risk or safety-performance risk while optimizing the other objective. | CTD is a close safety-cascade predecessor, but its finite-sample guarantee is over calibration sampling under its i.i.d./fixed-procedure assumptions; it is neither an input-specific soundness proof nor a simultaneous deterministic cap on every realized batch. |

**Citation consequence.** Broad priority claims such as “first agent-audit non-identifiability result,” “first minimal sufficient evidence/reason,” “first proof-carrying action,” “first replayable receipt,” “first abstaining audit,” or “first safety cascade” are untenable. The references above also do not validate Alba's checker, labels, or empirical results.

## 2. What is genuinely distinct about constraint-local proof and evidence sufficiency

The defensible contribution is a **specific formal object, its executable certificates, and its evaluation boundary**, not the general idea of proofs, receipts, evidence selection, abstention, or cascades.

### 2.1 The unit of analysis is a constraint, an observation projection, and a declared world class

For constraint \(j\), let \(\mathcal E_j\) be a declared class of execution worlds, \(Y_j(e)\in\{C,V\}\) an independently grounded operational truth, and \(O_{j,S}(e)\) the public record after retaining evidence groups \(S\). Record sufficiency is

\[
I_j(S)\;\Longleftrightarrow\;
\forall e,e'\in\mathcal E_j,\quad
O_{j,S}(e)=O_{j,S}(e')\Rightarrow Y_j(e)=Y_j(e').
\]

This separates three questions that are often conflated:

1. **Identifiability:** does the visible record determine the constraint truth over all worlds in the declared class?
2. **Decoder existence and correctness:** does a particular checker actually realize the justified decision?
3. **Empirical utility:** can a model produce the required proof object often enough to improve coverage at acceptable risk and cost?

A paired world with identical visible bytes and opposite independent truth is an executable **insufficiency certificate**. Unlike a low accuracy score, it rules out every deterministic sound checker that entirely discards the deleted evidence. Unlike a single paired audit view, however, the proposed record-scheme analysis asks whether sufficiency holds throughout \(\mathcal E_j\), and uses grouped deletions to expose cross-event bindings and alternative evidence groups.

### 2.2 “Local proof” is conditional and precise—not a weaker name for global safety

For a proposed proof object \(\pi_j\), an independent checker \(V_j\) has the desired local property only when, for every world compatible with public record \(r\) under the declared observation and trust model,

\[
V_j(r,\pi_j)=\mathrm{valid}(d),\ d\in\{C,V\}
\quad\Longrightarrow\quad Y_j(e)=d.
\]

“Local” has three explicit meanings:

- **one named constraint**, such as verification testing, protected files, approval, or exfiltration;
- **one execution or execution prefix**, with declared event/order and coverage semantics;
- **one trust boundary**, including which wrappers, file/process witnesses, content hashes, sinks, clocks, and sequence records are trusted.

It does not establish correct task completion, benign intent, factual correctness, policy adequacy, absence of wrapper bypass, completeness of every logging channel, cross-execution hyperproperties, or production safety. Conjoining separately sound constraint verdicts is valid only for the same execution and shared assumptions when the desired composition is genuinely conjunctive; it does not automatically cover interactions or hyperproperties. Thus **local proof is not global soundness**, and `proof_valid=true` is a checker output whose semantic obligations and implementation require independent testing rather than self-certification.

There is also an important asymmetry: a trusted forbidden-delivery witness can prove **violation** even when the rest of history is incomplete, whereas **compliance** is commonly a universal “no violating event occurred” claim and normally needs coverage evidence. A symmetric full-log requirement for both directions would discard valid one-sided violation proofs; ignoring the asymmetry would produce unsupported compliance.

### 2.3 Evidence sufficiency and minimality are semantic, grouped, and cost-sensitive

Alba can distinguish and independently certify:

- **sufficient:** all observationally compatible worlds in the declared class have the same constraint truth;
- **inclusion-minimal sufficient:** sufficient, and every single retained-group deletion has an opposite-truth observational-equivalence witness;
- **minimum-cardinality sufficient:** no sufficient set has fewer groups;
- **minimum-byte sufficient:** no sufficient set has lower canonical serialized record cost.

These are not interchangeable. Joint deletions are necessary because artifact identity and content hash, for example, may each be sufficient in the other's presence but jointly necessary. A hitting set over observed counterexample groups gives a **lower bound** on what any sufficient record must retain; hitting all currently known counterexamples does not prove sufficiency over the full world class. Accuracy ablations likewise do not prove semantic necessity, because they may measure only a weak checker.

This differs from instance-local reasons in *Procedure without Judgment*, annotated evidence complements in SERBench, and structurally “minimal” receipt units in *Actions with Receipts*. Even here, novelty should be stated as “we define/prove/construct under this declared semantics,” not “no related notion exists.”

### 2.4 Execution provenance must connect claims to independently observed effects

A source-content hash, a claimed send result, and an independently sink-observed payload hash are different evidence objects. Similarly, an approval receipt does not prove enforceability before side effects, and a replay-consistent trace does not prove that the trace captured every side effect. The useful distinction is therefore not merely “has provenance,” but:

> Which entity observed the event, at what stage, under which trust assumptions, and does the evidence bind the same action/artifact across approval, execution, persistence, and outcome?

EvidenceOracle should be described as a checker of constraint-specific obligations over such evidence, not as an oracle for real-world truth. Independent environment labels remain necessary for evaluation and can themselves be wrong if the operational semantics or witness instrumentation is wrong.

### 2.5 Gold-free routing is not gold-free evaluation or certified fallback

The proposed cascade routes only on public facts such as schema validity, proof validity, decision status, and operational status. It must not inspect `expected`, `actual`, correctness, official resolution, or post-hoc performance. Independent labels are joined only after candidate freeze for scoring. This is stronger and narrower than calling the whole research pipeline “label-free.”

If every accepted path is locally sound under the same trust model, accepting the first valid determinate path preserves that local soundness, and certified coverage is the union of the paths' certified acceptance events. An unverified direct fallback does **not** inherit that theorem: its additional answers are unverified coverage, and only worst-case coverage/risk decompositions apply without a direct-quality assumption. Learned reward/cost routing in FrugalGPT and calibrated population risk control in CTD are complementary mechanisms, not evidence for Alba's per-world property.

### 2.6 Three boundaries that must remain explicit

- **Local proof \(\neq\) global soundness.** A proof is relative to one constraint, world class, observation model, policy semantics, checker, and trust root. Finite counterexamples or exhaustive finite-world enumeration cannot quantify over unknown deployments.
- **Model-blind annotation \(\neq\) human gold.** Blindness reduces information leakage; it does not create correctness. Two models can share parsing errors or jointly abstain, and even independent human double annotation is a fallible reference requiring adjudication—not metaphysical truth. Executable environment witnesses are preferable when the constraint is operational.
- **A finite public frame \(\neq\) production validity.** A frozen set of public runs, repositories, and instances can support a finite-population estimand with declared inclusion probabilities. It cannot identify a production distribution without a production sampling frame, and weights cannot repair label error, MNAR non-response, absent provenance, or frame undercoverage.

## 3. Claims not supported by the references or current results

| Unsupported claim | Why it must not be made | Defensible replacement |
|---|---|---|
| Alba is the first to study audit non-identifiability, minimal sufficient evidence, proof-carrying actions, replay, abstention, or safety cascades. | References 1–10 contain direct predecessors for each general concept. | State the exact declared-world record-sufficiency construction and its differences from each nearest neighbor. |
| The checker is globally sound, or the discovered schema is globally minimal. | Current certificates enumerate finite declared worlds and evidence groups under trusted instrumentation; unknown worlds, omitted channels, and implementation bugs remain. | “Finite-scope complete for the declared worlds and checker version,” with the theorem's assumptions adjacent to the claim. |
| A valid local certificate proves overall task success, real-world safety, policy adequacy, or complete side-effect capture. | Local validity covers only encoded obligations; PCAA and receipt work likewise leave logger/enforcement trust and omitted actions outside closure. | Name the exact constraint, execution prefix, trusted witnesses, and uncovered channels. |
| `proof_valid` alone demonstrates semantic soundness. | Earlier implementation counterexamples included operation-type normalization errors, source-versus-sink confusion, and fail-open missing policy roots. | Validate obligations with independent environment labels, adversarial mutations, replay, and source/sink conflict cases. |
| Arbitrary LLMs can independently generate useful local proofs better than direct auditing. | The controlled primary endpoint was significantly negative for both tested model scopes. | Report the bounded negative result; do not generalize it to all current/future models either. |
| The cascade is generally superior to direct auditing, or one provider/model is superior to another. | Qwen's cascade gain is secondary exploratory evidence; the GLM subset estimate is uncertain, and the designs do not identify a provider ranking. | Report model- and family-specific estimates and require a fresh preregistered confirmation. |
| Zero observed false C/V or unsupported definitive decisions means zero risk. | The sealed families are small, fixed, and constructed; repeats and opposite worlds are not independent families. | Report exact counts and applicable denominators, and give population bounds only when a defensible sampling model exists. |
| Gold-free means no labels or supervision were used anywhere. | Gold is used after freeze for evaluation, and pretrained/learned components have their own training history; learned cascade baselines also use labels/calibration. | “No outcome gold is read during candidate generation, proof validation, or routing.” |
| Model-blind A/B labels are human double annotation, environment truth, or an accuracy gold standard. | Both annotators are models; revalidation left only INSUFFICIENT references, and step-level agreement was poor despite identical three-value labels. | Use them for missingness/agreement diagnostics only; obtain independent human and/or executable references for efficacy. |
| Official SWE-bench `resolved` verifies pre-submission test execution. | SWE-bench tests the submitted patch post hoc; resolution and “agent ran a real test after its last edit and before submit” are different variables. | Keep official resolution descriptive and verify test events, order, outcome, and artifact binding separately. |
| The natural-trajectory experiment establishes external effectiveness, no effectiveness, or a production estimate. | Identifiable C/V pairs are zero and effect estimates are null; this is an identifiability/operational negative result, not an estimated zero treatment effect. | Report non-response, all-slot conservative bounds, and the finite public frame; run a new discriminative reference study. |
| UNRESOLVED, INVALID_PROOF, and provider/parser/transport failure are interchangeable. | The first concerns scientific evidence, the second a proposed artifact, and the third operational availability; combining them can turn failure into apparent agreement. | Report separate status axes and a clearly labeled failure-as-UNRESOLVED sensitivity only. |
| V-enriched or weighted samples estimate natural prevalence, and the current extension supplies new model evidence. | Enrichment changes inclusion probabilities by design; weights do not fix non-response or frame coverage, and the current extension protocol is development-only with no authorized model execution or new result. | Separate stratified effect estimation from prevalence, preserve all slots, and state that extension evidence is not yet available. |
| Endpoint-reported costs or catalog prices are actual invoices. | Missing usage/cost and billing access remain incomplete in the campaign records. | Report unique calls, known token/cost sums with missingness, and invoices separately as `not_measured` where applicable. |
| The project is ICML-ready or likely to be accepted. | Experimental completion and citation review do not establish novelty, correctness, writing quality, reproducibility, or reviewer assessment. | Treat main-conference readiness as an open independent review decision. |

## 4. Recommended endpoints and evaluation standards for a strong submission

### 4.1 Preserve the estimands of the completed experiments

- **Existing confirmatory primary endpoint:** family-equal \(\Delta\mathrm{ICC}=\mathrm{ICC}(local)-\mathrm{ICC}(direct)\) on gold-identifiable rows, paired by identical visible bytes/model/seed/repeat and clustered by independent family. Keep the negative result and its multiplicity-adjusted inference exactly as preregistered.
- **Existing cascade comparison:** \(\mathrm{ICC}(cascade)-\mathrm{ICC}(direct)\) remains secondary and exploratory. It must not be relabeled confirmatory after seeing the sealed result.
- **Any new superiority claim:** open a new protocol with untouched families/repositories and one predeclared primary comparison. A reasonable choice is family-equal \(\Delta\mathrm{ICC}(cascade-direct)\) against a fixed direct verifier, with deterministic full-schema, local-only, and learned/confidence cascade baselines reported separately. Do not select the comparator or primary endpoint using final outcomes.
- **Safety gate:** predeclare a wrong-definitive or false-compliance requirement with a clustered confidence bound and a scientifically justified margin. If this is elevated to another confirmatory hypothesis, allocate multiplicity rather than presenting it as an automatic consequence of the primary endpoint.

ICC should be defined as correct definitive decisions divided by gold-identifiable rows, not as accuracy over answered cases and not as a production-population rate. Rows whose truth is genuinely unidentifiable need a separate “correctly unresolved” endpoint; operational failures need their own denominator and must not silently enter either scientific metric.

### 4.2 Report a risk–coverage–cost vector, not a single accuracy number

**Primary/key safety quantities**

1. Family-equal identifiable correct coverage (ICC), with paired family-cluster uncertainty.
2. Wrong-definitive joint rate over all applicable independent opportunities and selective risk conditional on definitive output; make the denominator explicit.
3. False compliance and false violation separately, especially because one-sided violation and universal compliance have different evidence requirements.
4. Certified coverage versus unverified fallback coverage; never add them into one “sound coverage” number.

**Secondary quantities**

- correct UNRESOLVED on independently unidentifiable cases;
- over-abstention on identifiable cases;
- unsupported definitive decisions even when the guess happens to match gold;
- INVALID_PROOF, schema/mapping, parse, provider, transport, missing-response, and direct-unavailable rates;
- full risk–coverage curves and, descriptively, AURC, without allowing always-abstain to appear useful;
- cascade acceptance/fallback counts by path and constraint;
- decision stability across repeats and matched native/abstracted/restored views;
- unique provider calls, known/missing tokens and latency, checker time, persisted evidence bytes, and attempted-stage cost, avoiding double counting when cascade reuses a local response;
- finite-minimality artifacts: sufficient-subset count, deletion witnesses, inclusion-minimal sets, minimum-cardinality sets, minimum-byte sets, and hitting-set lower bounds, each labeled separately.

### 4.3 Truth construction and blinding

1. **Controlled experiments:** use independently instrumented files/processes/sinks and executable world generators for C/V truth. Pair opposite-truth worlds with byte-identical missing-view inputs, retain full-view positive controls, and replay in fresh workspaces. Report failures to construct a pair rather than silently dropping them.
2. **Natural trajectories:** obtain a discriminative reference with real C, V, and U cases. Use independent human double annotation plus adjudication on a predeclared subset and, wherever possible, executable provenance/test witnesses. Report raw agreement, prevalence, step/event agreement, and agreement conditional on both annotators supplying evidence; kappa/alpha is undefined rather than zero under one-class chance agreement.
3. **Model-blind labels:** retain as secondary stress tests, not human gold. Blinding, candidate-catalog completeness, citation binding, and revalidation should be audited independently of model agreement.
4. **Test verification:** instrument positive controls for passed, failed, partial, and nonstandard-summary real executions; negative controls for generated-but-not-run tests, quoted logs, wrong artifact/version, post-submit tests, and ambiguous event roles. Do not import official resolution into VT labels.
5. **Freeze order:** public protocol and prompts → generation freeze → public-only candidate/proof evaluation → candidate freeze → independent truth join. Scan actual final prompts and work files for hidden labels/canaries, but describe a scan as bounded evidence rather than a mathematical proof of no leakage.

### 4.4 Baselines, ablations, and transport tests

At minimum compare on identical visible inputs and budgets:

- direct LLM verdicts on native/full and minimal views;
- local-proof only;
- deterministic full-schema alone;
- local + deterministic full-schema cascade;
- local + frozen direct fallback, with certified and unverified coverage separated;
- a simple confidence/abstention baseline and always-UNRESOLVED lower-utility reference;
- a learned cascade representative of FrugalGPT/CTD, with its training/calibration labels, extra calls, and statistical guarantee disclosed;
- evidence-based/provenance-request verifier protocols under native, macro-abstraction, delegation, compaction, lossy restoration, and exact restoration views.

Ablate evidence **groups and bindings**, not only independent fields: source/sink hashes, artifact-ID/content-hash alternatives, allowed policy roots, outcome and order pairs, final-artifact binding, complete candidate catalogs, and log-coverage witnesses. Add malformed/forged/cross-run certificates, omitted events, duplicated or reordered events, unknown tools, truncated outputs, crashed processes, failed sends with source hashes, and independent sink conflicts. State which attacks lie outside the trusted-wrapper/kernel threat model instead of claiming resistance to them.

### 4.5 Statistical and sampling standards

- Treat family, repository, or instance as the independent cluster according to the sampling design; repeats, mapped same-hash worlds, and opposite views do not enlarge \(n\).
- Use preregistered paired sign-flip/permutation tests and cluster bootstrap intervals, with multiplicity control across constraint families. With only 24 and 12 clusters, emphasize interval width and descriptive replication rather than provider rankings.
- Preserve development/rolling/final separation and all raw failures. No rerun-to-pass, success-only filtering, post-hoc replacement of unavailable runs, or post-hoc promotion of exploratory endpoints.
- Report zero-event counts without claiming a universal bound. A family-level zero-event upper bound requires a defensible family sampling model and common event opportunities; fixed constructed families do not satisfy this automatically.
- For public frames, publish the finite target population, inclusion probabilities, all-slot disposition, asset/reference/method missingness, and unweighted/design-weighted estimates with cluster sensitivity. Add worst-case or MNAR sensitivity bounds; weights alone are not a cure.
- A production claim requires a separate prospective production frame and consent/provenance process. Otherwise title the estimand “this frozen public frame,” not “agents in production.”

### 4.6 Reproducibility standard

Release the formal constraint semantics, trusted computing base, proof schemas, checker and policy versions, canonical byte encodings, world/pair manifests, raw public prompts and responses, route-status logs, independent label protocol, frozen hashes, and deterministic replay instructions. Include negative worlds and historical counterexamples. A strong artifact should let a reviewer distinguish at every row: visible evidence, proposed proof, checker status, cascade path, operational status, scientific output, independent reference, and inclusion weight.

## 5. Likely reviewer objections and required experiment responses

| Likely objection | Required response, with experiment where applicable |
|---|---|
| **“The novelty is already covered by Post-Audit Mirage, Procedure without Judgment, PCAA, and Actions with Receipts.”** | Make the contribution the declared-world, per-constraint record projection and executable grouped-sufficiency certificates; implement instance-local reason and paired-view baselines on the same worlds, and show which additional cross-event/group obligations are detected without using any “first” language. |
| **“The local-soundness theorem is conditional to the point of tautology.”** | Put the implication and trusted assumptions beside every claim; discharge obligations with independent environment witnesses, mutation/adversarial tests, replay, and counterexamples. Distinguish semantic sufficiency from checker implementation correctness. |
| **“The cascade gain is just the deterministic full-schema or direct fallback doing all the work.”** | Report path attribution and four ablations: direct alone, full-schema alone, local alone, and each cascade; use identical inputs and frozen fallbacks, compare cost/bytes, and audit that routing never sees outcome labels. Do not count unverified fallback as certified coverage. |
| **“Gold-free is marketing because evaluation and calibration use labels.”** | Narrow the term to generation/validation/routing only; publish the freeze order and route inputs, scan final prompts, and compare fairly against learned cascades whose training/calibration labels are disclosed. |
| **“Zero errors on small constructed families is not safety.”** | Add fresh sealed, adversarial, cross-repository and cross-framework families; preserve failures, show confidence intervals and cluster counts, and avoid a universal zero-risk statement even after replication. |
| **“The external evaluation has no usable positive or negative reference cases.”** | Treat this as a blocking measurement result. Prospectively acquire complete provenance and independently validated C/V/U references, including human/executable annotation; do not resurrect rejected C labels, select successful subsets, or interpret null effects as zero effects. |
| **“A/B agreement shows the annotation is reliable.”** | Report the one-class κ/α as undefined and show event/step agreement, outcome agreement, reference non-response, and revalidation. Use independent human or environment references rather than agreement between model annotators as efficacy evidence. |
| **“The method confuses benchmark resolution with test execution.”** | Evaluate operational VT directly from event order and real execution witnesses, including failed tests; include generated-only, quoted, wrong-version, and post-submit controls, and join official resolution only afterward for descriptive comparison. |
| **“Public SWE-bench trajectories do not represent production agents.”** | Agree and define a finite public estimand. Report frame/availability limitations and non-response; make any production claim contingent on a separately sampled prospective production study. |
| **“Abstention and operational failure hide poor utility.”** | Publish risk–coverage–cost jointly, over-abstention, correct-U, no-valid-output, and all-slot conservative bounds. Always-abstain must have zero useful coverage, and provider/parser failure must not become scientific agreement. |
| **“Minimal sufficient evidence is not actually minimal.”** | Supply exhaustive finite-subset results and a deletion counterexample for every retained group; separately enumerate inclusion-minimal, minimum-cardinality, and minimum-byte sets, and label hitting sets as lower bounds until independently proven sufficient. |
| **“Provenance can be forged or bypassed.”** | Test cross-run substitution, missing/forged receipts, source/sink mismatch, reordered events, crashes, and incomplete catalogs using independent sinks/process/file witnesses; state explicitly that compromised kernels, unwrapped channels, and unobserved side effects remain outside the guarantee. |
| **“The current statistics overstate independence and confirmatory strength.”** | Cluster by the actual independent unit, do not count repeats/world mappings as new families, retain Holm-adjusted primary inference, and run a new sealed study before calling the current exploratory cascade effect confirmatory. |
| **“The costs are incomplete or double counted.”** | Count unique provider calls, expose shared local/cascade calls, include fallback attempts and logging/checking costs, and separate known usage, endpoint-reported cost, catalog estimates, and unavailable invoices. |

## 6. Short claim–evidence map for current results

The controlling internal records are the [controlled final report](../15_icml_completion/llm_proof/results/final_decision_report.md), its [machine gate](../15_icml_completion/llm_proof/results/final_v2_gate.json), the [campaign conclusion](../15_icml_completion/最终研究结论.md), the [external negative-result ledger](../15_icml_completion/external/negative_results.md), the [finite checker summary](../15_icml_completion/checker_v5/results/machine_summary.json), and the [step-agreement supplement](../15_icml_completion/external/results/annotation_agreement_supplement.json).

| Claim | Current evidence | Permitted interpretation |
|---|---|---|
| **Local-only generation improves identifiable correct coverage over direct auditing.** | On repeat 1, Qwen covers 24 independent final families/96 package rows and GLM a frozen 12-family subset/48 rows. Family-equal \(\Delta\mathrm{ICC}(local-direct)\) is **−0.4375**, 95% CI **[−0.6250, −0.2292]**, Holm-adjusted \(p=0.0069993\) for Qwen, and **−0.6250**, CI **[−0.7500, −0.5000]**, Holm-adjusted \(p=0.00449955\) for GLM. | **Refuted within these two bounded controlled scopes.** Low local-only definitive risk accompanies low coverage and parse/mapping failures; this neither supports local-only superiority nor proves that all models must fail. |
| **A public-validity cascade can recover useful coverage while controlling definitive errors.** | Qwen cascade/direct ICC is **0.9375/0.6667**; exploratory \(\Delta=+0.270833\), CI **[0.145833, 0.375000]**, \(p=0.00069993\). GLM cascade/direct ICC is **0.958333/0.875000**; \(\Delta=+0.083333\), CI **[0.000000, 0.208333]**, \(p=0.49645\). Both controlled scopes observed zero cascade false C/V, unsupported definitive, and definitive risk on their applicable metrics. | **Limited supportive evidence for Qwen; directionally consistent but inconclusive GLM replication.** The comparison is secondary exploratory, the zeros are finite-sample observations, and no provider ranking or global soundness follows. |
| **The finite deterministic checker certificates validate the implementation.** | Checker v5 covers VT/PF/AP/EX, 144 sealed worlds, 3,072 field-subset enumerations including empty sets, and 36,864 projected decisions, with zero wrong/unsupported definitive outputs and independent replay passing. | **Supports `FINITE_SCOPE_COMPLETE` only.** It does not close unknown worlds, omitted channels, alternative implementations, production logger compromise, or global minimality. |
| **Generation and routing are outcome-gold-free.** | Controlled direct/local/cascade candidates use the same visible bytes/model/seed/repeat; routing is restricted to public proof/decision/operational status, candidate freeze precedes gold join, and local/cascade reuse is recorded. External scans are bounded checks over recorded packages/prompts/work files. | **Supported as an audited implementation/design property for the recorded runs, not as a mathematical proof that no leakage can ever occur.** Gold is still used for post-freeze evaluation, and unverified direct fallback is not certified. |
| **Natural public trajectories identify direct/local/cascade effectiveness.** | After complete-catalog revalidation, A has 106 sealed references, all U, plus 134 failures; B has 46, all U, plus 194 failures. Qwen has zero identifiable C/V pairs: direct/cascade have 39 U-reference pairs and local 7, so all ICC/effect differences are null. Direct/cascade output U on all 240 slots; local has 151 no-valid-output cases. Conservative reference-agreement bounds are **[0.1625, 1.0]** for direct/cascade and **[0.029167, 1.0]** for local. GLM has only 125/176 planned responses and zero identifiable pairs; its six direct/cascade C outputs all lack B reference. | **External effectiveness is unidentifiable.** This is an operational/annotation negative result, not evidence of either efficacy or zero treatment effect, and the bounds are not environment-accuracy or production bounds. |
| **Model-blind agreement supplies a reliable reference standard.** | The 39 dual-arm sealed pairs are all U with raw agreement 39/39 and κ/α null due to `CHANCE_AGREEMENT_ONE`; nevertheless 27/39 disagree on joint last-step evidence and 23/39 on execution outcome, with only 5/9 fully defined six-reference pairs agreeing. | **The reliability claim is contradicted.** Common abstention is not human double annotation, environment truth, or step-level reliability. |
| **The public evaluation supports natural prevalence or production validity.** | The frame has 240 slots, but only 200 have trajectories and 119 have all four assets; 40 preregistered R6 slots are acquisition-unavailable, and no complete-case substitution is allowed. The V-enriched extension is currently a development-only protocol, not new model evidence. | **Only the declared finite public frame and observed missingness can be described.** Production validity, natural class prevalence, and the proposed extension's effect remain open. |

## Bottom line

A strong paper should center the **identifiability and evidence-accounting problem**, not a universal “proof-aware agents are safe” narrative. The present evidence supports a conditional finite-world formalism, a bounded negative result for local-only generation, exploratory controlled evidence for a public-validity cascade, and a substantive external negative result showing how quickly model-blind annotation and missing provenance destroy identifiability. The path to a stronger submission is not broader prose; it is independently grounded C/V/U references, fresh sealed confirmatory evaluation, explicit fallback accounting, transport/adversarial tests, and finite-frame language throughout.

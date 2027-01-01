<p align="center"><img src="apps/web/public/reference/mark.svg" alt="Moaref" width="64" height="64"></p>

<h1 align="center">Moaref</h1>

<p align="center"><strong>Give every referral a visible next step</strong></p>

Moaref connects the employee who knows a great candidate with the team that needs to hire. Explain reward terms up front, share a personal referral link and follow progress from introduction to the reward decision.

<p align="center">
<a href="docs/guide/en/features.md"><img src="docs/guide/badges/features.svg" alt="11 Guides" height="28"></a>
<a href="docs/guide/en/interfaces.md#http-operations"><img src="docs/guide/badges/interfaces.svg" alt="177 API" height="28"></a>
<a href="docs/guide/en/agents.md#registered-workflows"><img src="docs/guide/badges/agents.svg" alt="2 Workflows" height="28"></a>
<a href="docs/guide/en/interfaces.md#mcp-tools"><img src="docs/guide/badges/tools.svg" alt="58 MCP tools" height="28"></a>
<a href="docs/guide/en/deployment.md#deploy-kubernetes"><img src="docs/guide/badges/kubernetes.svg" alt="4 Workloads" height="28"></a>
</p>

<p align="center">
<a href="DEVELOPMENT.md"><img src="docs/guide/badges/python.svg" alt="Python" height="28"></a>
<a href="docs/guide/en/interfaces.md"><img src="docs/guide/badges/fastapi.svg" alt="FastAPI" height="28"></a>
<a href="docs/architecture/system.json"><img src="docs/guide/badges/postgres.svg" alt="PostgreSQL" height="28"></a>
<a href="docs/guide/en/index.md"><img src="docs/guide/badges/web.svg" alt="Next.js" height="28"></a>
</p>

<p align="center">
<a href="docs/guide/en/index.md">Start here</a> · <a href="docs/guide/en/features.md">Features</a> · <a href="docs/guide/en/agents.md">AI agents</a> · <a href="docs/guide/en/deployment.md#deploy-kubernetes">Kubernetes</a> · <a href="docs/guide/en/deployment.md#deploy-infrastructure">OpenTofu &amp; Terraform</a> · <a href="docs/guide/en/interfaces.md">API and MCP</a> · <a href="docs/explore.html">Interactive manual (open from checkout)</a>
</p>

<p align="center">
<a href="docs/guide/en/features.md">
<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/images/journey.png">
  <img src="docs/images/journey.gif" alt="Moaref workflow. Publish and accept terms → Create a personal referral link → Track hiring progress" width="100%">
</picture>
</a>
</p>

**1** [Publish and accept terms](docs/guide/en/features.md#topic-program-terms) · **2** [Create a personal referral link](docs/guide/en/features.md#topic-share-link) · **3** [Track hiring progress](docs/guide/en/features.md#topic-referral-pipeline)

### Inside Moaref

Give employees a clear way to refer someone and follow the outcome. Employee referrals — programmes, share links, referral tracking, rewards and payroll export.

[![Moaref home in dark mode](docs/images/resana-dark.png)](docs/guide/en/index.md)

## Start with a real task

### Trace a referral from its first click to a reward

Open referrals for one role. Set eligibility and the reward milestone, then preview the invitation an employee will share. Follow the first referral from receipt through review to a recorded reward decision.

**[Find four draft jobs with no reward amount yet displayed and no active referral links.](docs/guide/en/features.md#topic-referable-jobs)**

![Find four draft jobs with no reward amount yet displayed and no active referral links.](docs/images/workspace.png)

### Follow the workflow

<p align="center"><img src="docs/guide/figures/guide-program-terms.svg" alt="Publish and accept terms" width="624"></p>

| Step | Guide | How to check your work |
| --- | --- | --- |
| 1 | [Publish and accept terms](docs/guide/en/features.md#topic-program-terms) | Open the published terms as a member and check which version you’re accepting. |
| 2 | [Create a personal referral link](docs/guide/en/features.md#topic-share-link) | Check the attribution on the personal link. Creating a link alone earns no reward. |
| 3 | [Track hiring progress](docs/guide/en/features.md#topic-referral-pipeline) | Match the hiring decision to the referral and clear review flags before payment. |

**[Compare the referral rewards shown for the four draft jobs.](docs/guide/en/features.md#topic-referable-jobs)**

![Compare the referral rewards shown for the four draft jobs.](docs/images/workflow.png)

> [!TIP]
> **The source and reward rule match the program.** Open the program terms that applied on the referral date. Match the originating link and applicant before recording a reward. If two people claim the same referral, check the attribution history.

**[Check how the job and department rules change the default reward.](docs/guide/en/features.md#topic-program-rules)**

![Check how the job and department rules change the default reward.](docs/images/detail.png)

### Explain the reward before you open referrals

Check which reward rule applies to the job. Before publishing the terms, make sure the draft explains who qualifies, the reward amount and when it is due. This example still needs those details.

**[Check the two million toman reward for the Product designer draft before referrals open.](docs/guide/en/features.md#topic-referable-jobs)**

![Check the two million toman reward for the Product designer draft before referrals open.](docs/images/page.png)

## AI agents and human review

<p>
<a href="docs/guide/en/agents.md"><img src="docs/guide/badges/copilot.svg" alt="AI assistant" height="28"></a>
<a href="docs/guide/en/agents.md#access-and-effects"><img src="docs/guide/badges/permissions.svg" alt="Permissions" height="28"></a>
</p>

Open Copilot in the relevant account. Try this request against a record you can inspect.

<p align="center"><img src="docs/guide/figures/ai.svg" alt="Request, assistant and review in Moaref" width="624"></p>

> [!NOTE]
> List the roles accepting referrals in Moaref. Show today’s reward and the end date of any active campaign for each role. Do not share a link.

Choose **Find roles open to referrals** in the workflow guide. The registered agent is `resana.hire_copilot`. This sequence uses registered tools. Match the referral to the correct job and program version. A hire and an approved reward have separate evidence. Resolve duplicates and appeals before preparing a payroll batch.

<details>
<summary>Trace the agent’s tool calls</summary>

```mermaid
sequenceDiagram
    actor Person
    participant Run as Workflow
    participant P0 as Moaref
    Person->>Run: moaref_roles
    Note over Person,Run: Check account, permissions and inputs
    Run->>P0: list_referable_jobs
    P0-->>Run: Result or request for review
    Run-->>Person: Inspect the record and any outstanding decision
```

</details>

> [!IMPORTANT]
> Check the active account and workspace before confirming a proposal. If a tool stops at a permission or approval step, inspect the saved record before retrying.

[![The Moaref AI guide and example request](docs/images/assistant-guide.png)](docs/guide/en/agents.md)

> [!CAUTION]
> A copied link can carry someone else’s referral attribution. Verify the original referrer and the qualifying milestone before approving a payout.

**[Preview the employee referral instructions while the terms are still a draft.](docs/guide/en/features.md#topic-program-terms)**

![Preview the employee referral instructions while the terms are still a draft.](docs/images/context.png)

## System design

Moaref connects a program, a job and a referrer. Review the referral stage before checking reward eligibility. Saving a draft does not notify a candidate. Kadr supplies hiring progress for linked roles. In Core, compare referrals with direct applications and Ahanroba pools while retaining each source's own totals.

[![Moaref system architecture, components and data flow](docs/images/system-design.png)](docs/images/system-design.svg)

Open the [architecture explorer](docs/architecture/explore.html) in your checkout. Select a service to follow the request, trace a Copilot review or change replica counts to see how Kubernetes resource requests change.

[Open the vector diagram](docs/images/system-design.svg) · [Diagram source](docs/architecture/system.py) · [Components and data paths](docs/architecture/system.json) · [Rendering instructions](docs/architecture/render.md)

<details>
<summary>Trace an individual request</summary>

```mermaid
flowchart LR
  U["Referral lead"] --> W["Program and referral link"]
  W --> P["Moaref API"]
  P --> C["Attribution and eligibility"]
  C --> S[("A recorded referral")]
  U -. "Connected workflow" .-> A["Resana Copilot"]
  A --> G["Core identity and tool policy"]
  G --> P
  A -. "Optional inference" .-> M["Model router"]
  S --> V["Referrals"]
```

</details>

**177 documented HTTP operations** · **58 MCP tools** · **2 guided workflows** · **11 feature guides**

Use the [interface inventory](docs/guide/en/interfaces.md) to identify the operation and its product. The [interactive reference](apps/web/public/reference/index.html) includes the exported request and response definitions. A registered tool still needs the relevant user's access and an enabled product.

## Install with Docker

<p>
<a href="docs/guide/en/deployment.md#deploy-docker"><img src="docs/guide/badges/docker.svg" alt="Docker Compose" height="28"></a>
</p>

Run these commands in a checkout of this repository with Docker, Compose v2 and Make available. Use separate test identities for a referrer and reviewer. Open the share link as a guest and check its organization. Leave payroll delivery disconnected during local rehearsal.

```bash
set -eu
make dev
```

Open [the development site](http://localhost:3000). Reserve the published host ports `2525`, `3000`, `3001`, `5432`, `8000`, `8025`, `8080`, `8081` when running the complete development stack. Use the same Compose project when reading the logs.

```bash
docker compose ps
docker compose logs --tail=60 web api share worker
```

[Deployment guide](docs/guide/en/deployment.md) · [First workflow](docs/guide/en/features.md) · [Developer setup](DEVELOPMENT.md)

## Kubernetes and Helm

<p>
<a href="docs/guide/en/deployment.md#deploy-kubernetes"><img src="docs/guide/badges/helm.svg" alt="Helm" height="28"></a>
</p>

<p align="center"><img src="docs/guide/figures/kubernetes.svg" alt="Moaref Helm chart and 4 workloads" width="624"></p>

The [moaref chart](deploy/helm/moaref/Chart.yaml) describes 4 application components. Inspect its [values](deploy/helm/moaref/values.yaml) and render a preview before selecting an environment.

```bash
set -eu
umask 077
chart=deploy/helm/moaref
helm dependency build "$chart" --skip-refresh
helm lint "$chart"
preview=$(mktemp)
helm template moaref "$chart" --namespace resana > "$preview"
grep '^kind:' "$preview" | sort | uniq -c
printf 'Review %s locally\n' "$preview"
```

| Chart key | Enabled | Replicas | CPU request | Memory request | Autoscaling |
| --- | --- | --- | --- | --- | --- |
| `components.web` | Yes | 3 | 100m | 192Mi | HPA 3–10 |
| `components.api` | Yes | 3 | 250m | 256Mi | HPA 3–20 |
| `components.worker` | Yes | 2 | 200m | 256Mi | KEDA 2–8 |
| `components.share` | Yes | 2 | 150m | 192Mi | HPA 2–12 |

At the chart minimum, 10 application pods request 1.75 CPU cores and 2,240 MiB of RAM. [Compare replica counts](docs/explore.html?lang=en#kubernetes) in the downloaded guide and export the estimate as JSON.

The table shows requests per replica and the chart’s autoscaling range. A dash means the value is unspecified. KEDA workloads require its operator and event sources.

> [!WARNING]
> Allow capacity for data services, system pods and overlapping replicas during a rollout. Keep cluster credentials and production values out of the checkout.

Check the public share endpoint separately from the internal API. A referral may be visible while its reward is still awaiting a worker or review. Compare program version and event timestamps before reprocessing a batch.

## Ansible release checks

<p>
<a href="docs/guide/en/deployment.md#deploy-ansible"><img src="docs/guide/badges/ansible.svg" alt="Ansible" height="28"></a>
</p>

Use [the release playbook](deploy/ansible/release.yml) from the product checkout. The initial check leaves the cluster unchanged. Prepare an absolute, private values file for your target environment.

```bash
python3.13 -m venv .release-venv
. .release-venv/bin/activate
python -m pip install ansible==13.8.0
ansible-galaxy collection list kubernetes.core
helm version --short
ansible-playbook -i localhost, deploy/ansible/release.yml --check
```

[Review values, rollout and recovery](docs/guide/en/deployment.md) before enabling an install. Choose a single owner for a release. Check the existing state before switching tools.

## OpenTofu, Terraform and GitOps

<p>
<a href="docs/guide/en/deployment.md#deploy-infrastructure"><img src="docs/guide/badges/tofu.svg" alt="OpenTofu" height="28"></a>
<a href="deploy/cloud/preview/main.tf"><img src="docs/guide/badges/terraform.svg" alt="Terraform" height="28"></a>
<a href="docs/guide/en/deployment.md#deploy-vagrant"><img src="docs/guide/badges/vagrant.svg" alt="Vagrant" height="28"></a>
<a href="docs/guide/en/deployment.md#deploy-flux"><img src="docs/guide/badges/flux.svg" alt="Flux GitOps" height="28"></a>
</p>

<p align="center"><img src="docs/guide/figures/infrastructure.svg" alt="OpenTofu, Helm and Terraform" width="624"></p>

Compare a local render of the moaref chart with the Helm provider. Install Python 3.10+, Helm 3 and one of the two supported engines. Pick one command and set the preview Kubernetes version to match your target.

```bash
python3 deploy/cloud/run.py preview tofu --kube-version 1.35.0
python3 deploy/cloud/run.py preview terraform --kube-version 1.35.0
```

The sample chart renders **51 Kubernetes objects** without test hooks. Open the [OpenTofu guide](docs/explore.html?lang=en&engine=tofu#infrastructure) or [Terraform guide](docs/explore.html?lang=en&engine=terraform#infrastructure) in the checkout to compare the JSON counts, then review the plan with the release owner.

| Path | What it does |
| --- | --- |
| [OpenTofu and Terraform](deploy/cloud/preview/main.tf) | Compare resources by kind with a provider plan. The preview has no writable release. |
| [Remote state](deploy/cloud/release/main.tf) | Prepare a separate stage, review the Kubernetes namespace and lock state before applying a plan. |
| [Vagrant lab](deploy/cloud/Vagrantfile) | Package the chart at HEAD. Compare both engines in an isolated Ubuntu or Debian guest. |
| [Flux GitOps](deploy/cloud/run.py) | Generate a suspended HelmRelease for a reviewed Git source and a namespace-scoped values Secret. |

### Verify a release from GitHub and GHCR

<p>
<a href="docs/releases.md"><img src="docs/guide/badges/ghcr.svg" alt="GHCR" height="28"></a>
<a href=".github/workflows/release.yml"><img src="docs/guide/badges/signatures.svg" alt="Signatures" height="28"></a>
</p>

[Download the release package](https://github.com/resana-ai/moaref/releases) · [Browse GitHub Packages](https://github.com/orgs/resana-ai/packages)

Before rolling out Moaref, match the signed container images to the Helm chart and Git commit. The [release guide](docs/releases.md) lists the image paths, checksums and verification commands.

[Follow the release, VM and GitOps instructions](docs/guide/en/deployment.md) · [Explore the interactive guide](docs/explore.html#infrastructure)

## Explore the guides

[![Moaref interactive manual in dark mode](docs/images/manual-dark.png)](docs/explore.html)

Open `docs/explore.html` from the checkout in your browser. Select a numbered part of the illustration, search for a feature with **Ctrl+K** and follow its links to the relevant API and agent tools. The Markdown editions work directly in the repository.

[English guides](docs/guide/en/index.md) · [Workflow steps](docs/guide/en/agents.md) · [API inventory](docs/guide/en/interfaces.md)

[Docker Compose](docs/guide/en/deployment.md#deploy-docker) · [Helm](docs/guide/en/deployment.md#deploy-kubernetes) · [Ansible](docs/guide/en/deployment.md#deploy-ansible) · [OpenTofu and Terraform](docs/guide/en/deployment.md#deploy-infrastructure) · [Vagrant](docs/guide/en/deployment.md#deploy-vagrant) · [Flux](docs/guide/en/deployment.md#deploy-flux)

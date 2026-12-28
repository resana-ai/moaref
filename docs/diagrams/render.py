"""Architecture and deployment diagrams of this repo, rendered into docs/media/ by docs.yml.

    uv run --group docs python docs/diagrams/render.py      (needs Graphviz)

Nodes use the Resana product icons from the vendored design system and the Resana palette.
"""

from pathlib import Path

from diagrams import Cluster, Diagram, Edge
from diagrams.custom import Custom
from diagrams.k8s.clusterconfig import HPA
from diagrams.k8s.compute import Cronjob, Deployment, Job
from diagrams.k8s.network import Ingress, Netpol
from diagrams.k8s.podconfig import Secret
from diagrams.onprem.database import Postgresql
from diagrams.onprem.inmemory import Redis
from diagrams.onprem.monitoring import Grafana, Prometheus
from diagrams.onprem.network import Envoy
from diagrams.onprem.queue import Kafka
from diagrams.onprem.security import Vault
from diagrams.programming.framework import FastAPI, NextJs

PRODUCT = "moaref"
TITLE = "Moaref"
ROOT = Path(__file__).resolve().parents[2]
MEDIA = ROOT / "docs" / "media"
BRAND = ROOT / "packages" / "ui" / "brand"
COPPER, RED, VIOLET, SKY = "#FF9A4D", "#FF5C47", "#8B5CF6", "#38BDF8"
INK, PAPER = "#0B1020", "#F6F4EF"
GRAPH = {
    "bgcolor": PAPER,
    "fontname": "Sora",
    "fontcolor": INK,
    "fontsize": "22",
    "pad": "0.5",
    "nodesep": "0.45",
    "ranksep": "0.8",
}
NODE = {"fontname": "Sora", "fontsize": "12", "fontcolor": INK}


def brand_icon(pid: str) -> str:
    product = BRAND / "products" / pid / f"{pid}-icon-512.png"
    return str(product if product.exists() else BRAND / "png" / "resana-icon-512.png")


def box(label: str, color: str) -> Cluster:
    attrs = {"bgcolor": "#FFFFFF", "pencolor": color, "penwidth": "2", "style": "rounded"}
    return Cluster(label, graph_attr=attrs | {"fontname": "Sora", "fontcolor": INK})


def line(color: str, label: str = "", style: str = "solid") -> Edge:
    return Edge(color=color, label=label, style=style, penwidth="2", fontname="Sora")


def architecture() -> None:
    with Diagram(
        f"{TITLE} — architecture",
        filename=str(MEDIA / "architecture"),
        show=False,
        direction="LR",
        graph_attr=GRAPH | {"splines": "spline"},
        node_attr=NODE,
        outformat="png",
    ):
        product = Custom(TITLE, brand_icon(PRODUCT))
        core = Custom("Resana Core\nPlatform API · comms · files", brand_icon("resana"))
        with box("apps", VIOLET):
            web = NextJs("web\nHR panel · employee portal\n/apply for friends")
            share = FastAPI("share\n/r links · cards · QR")
            api = FastAPI("api\nREST /v1 · MCP /mcp\nbot hooks")
            worker = FastAPI("worker\noutbox · deliveries\nloops + CronJobs")
        with box("state", SKY):
            db = Postgresql("PostgreSQL 18\nRLS per tenant")
            cache = Redis("Valkey\nclick buffer · limits")
        bus = Kafka("Kafka\nCloudEvents")
        ats = Custom("Any ATS\nKadr · webhook · email · CSV", brand_icon("kadr"))
        product >> line(INK, style="invis") >> web
        web >> line(COPPER, "typed client") >> api
        web >> line(VIOLET, "Sign in with Resana", "dashed") >> core
        share >> line(COPPER, "link lookup · click batches") >> api
        share >> line(SKY) >> cache
        api >> line(SKY) >> [db, cache]
        worker >> line(SKY) >> db
        worker >> line(VIOLET, "outbox relay") >> bus
        bus >> line(VIOLET, "core.* kadr.* pazira.*", "dashed") >> worker
        worker >> line(RED, "signed deliveries") >> ats
        api >> line(RED, "/platform/v1", "dashed") >> core


def deployment() -> None:
    with Diagram(
        f"{TITLE} on Kubernetes",
        filename=str(MEDIA / "deployment"),
        show=False,
        direction="TB",
        graph_attr=GRAPH,
        node_attr=NODE,
        outformat="png",
    ):
        gateway = Envoy("Envoy Gateway")
        core = Custom("Resana Core", brand_icon("resana"))
        bus = Kafka("Kafka")
        vault = Vault("Vault")
        with box(f"namespace: {PRODUCT}  ·  oci://ghcr.io/resana-ai/charts/{PRODUCT}", VIOLET):
            route = Ingress(f"HTTPRoute\n{PRODUCT}.resana.ai")
            with box("web (Next.js)", COPPER):
                web = Deployment(f"{PRODUCT}-web")
                HPA("HPA") >> line(COPPER, style="dashed") >> web
            with box("api (FastAPI)", SKY):
                api = Deployment(f"{PRODUCT}-api")
                HPA("HPA") >> line(SKY, style="dashed") >> api
            with box("share (FastAPI)", COPPER):
                share = Deployment(f"{PRODUCT}-share")
                HPA("HPA") >> line(COPPER, style="dashed") >> share
            with box("worker", VIOLET):
                worker = Deployment(f"{PRODUCT}-worker")
                HPA("KEDA\nKafka lag") >> line(VIOLET, style="dashed") >> worker
            with box("jobs", VIOLET):
                Cronjob("CronJobs\nAsia/Tehran")
                migrate = Job("migrations\nPreSync")
            with box("config & policy", RED):
                secret = Secret("ExternalSecret")
                Netpol("NetworkPolicy\ndefault deny")
            with box("state", SKY):
                db = Postgresql(f"{PRODUCT}-pg\nCloudNativePG + PgBouncer")
                cache = Redis("Valkey")
        prometheus = Prometheus("Prometheus\nSloth SLOs")
        grafana = Grafana("Grafana")
        gateway >> line(COPPER) >> route
        route >> line(COPPER, "/") >> web
        route >> line(SKY, "/api") >> api
        route >> line(COPPER, "/r /c /q") >> share
        web >> line(COPPER) >> api
        share >> line(COPPER) >> [api, cache]
        api >> line(SKY) >> [db, cache]
        worker >> line(SKY) >> db
        worker >> line(VIOLET, "outbox") >> bus
        api >> line(VIOLET, "/platform/v1", "dashed") >> core
        vault >> line(RED, "ESO") >> secret
        migrate >> line(SKY, style="dashed") >> db
        api >> line(COPPER, "/metrics", "dashed") >> prometheus >> line(COPPER) >> grafana


if __name__ == "__main__":
    MEDIA.mkdir(parents=True, exist_ok=True)
    architecture()
    deployment()

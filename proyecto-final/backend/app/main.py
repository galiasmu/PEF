"""Servidor: arma el pipeline una sola vez y reparte cada resumen a todos los clientes.

    fuente ──► productor ──► cola ──► ventanas ──► sentimiento ──► resumen ──► clientes

El pipeline arranca junto con el servidor (``lifespan``) y es único: no
importa cuántas pestañas del dashboard estén abiertas, se consulta a YouTube
y se usa el modelo una sola vez por ventana. Desde el dashboard se puede
pedir otro video: el pipeline se reinicia con ese video y se avisa a todos.

Mensajes del servidor al dashboard (JSON):

- un resumen por ventana (ver ``summarize``);
- ``{"target": {"type": ..., "id": ...}}``: qué video o canal se está analizando;
- ``{"error": "..."}``: el link que mandó el cliente no sirve.
"""
import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import aclosing, asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from .aggregator import summarize
from .config import settings
from .pipeline import produce, time_windows
from .sentiment import SentimentAnalyzer, load_model
from .sources import build_source, video_id_from_url
from .trends import TrendingTopics

logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(name)s - %(message)s")
log = logging.getLogger(__name__)

clients: set[WebSocket] = set()  # clientes conectados al WebSocket


async def broadcast(message: dict) -> None:
    """Envía el mensaje a todos los clientes; descarta los que ya no responden."""
    for ws in list(clients):
        try:
            await ws.send_json(message)
        except Exception:
            clients.discard(ws)


def log_task_error(task: asyncio.Task) -> None:
    """Si una tarea en segundo plano termina por un error, lo deja registrado en el log.

    Sin esto, un error en el productor o en el pipeline lo detendría en silencio:
    el dashboard seguiría "Conectado" pero sin recibir datos.
    """
    if not task.cancelled() and task.exception() is not None:
        log.error("La tarea %s se detuvo por un error", task.get_name(),
                  exc_info=task.exception())


async def run_pipeline(analyzer: SentimentAnalyzer, source: AsyncIterator[list[dict]]) -> None:
    """Procesa el stream de comentarios ventana por ventana, hasta que lo cancelen.

    El productor corre como una tarea aparte, así sigue trayendo comentarios
    mientras se analiza la ventana anterior. El modelo corre en otro hilo
    (``asyncio.to_thread``) para no frenar al resto.
    """
    queue = asyncio.Queue(maxsize=settings.max_queue)
    trends = TrendingTopics(settings.trend_seconds)
    async with aclosing(source):
        producer = asyncio.create_task(produce(source, queue), name="productor")
        producer.add_done_callback(log_task_error)
        try:
            async for window in time_windows(queue, settings.window_seconds):
                texts = [comment["text"] for comment in window]
                scores = await asyncio.to_thread(analyzer.analyze, texts)
                for comment, sentiment in zip(window, scores):
                    comment["sentiment"] = sentiment
                await broadcast(summarize(window, trends))
        finally:
            producer.cancel()
            await asyncio.gather(producer, return_exceptions=True)


class Pipeline:
    """El pipeline del servidor: qué se analiza (``target``) y la tarea que lo procesa.

    Hay uno solo para todos los clientes. Para analizar otro video se cambia
    ``target`` y se llama a ``start``, sin reiniciar el servidor.
    """

    def __init__(self, analyzer: SentimentAnalyzer):
        self.analyzer = analyzer
        self.target = {"type": settings.target_type, "id": settings.target_id}
        self.task: asyncio.Task | None = None

    def start(self) -> None:
        """Cancela el pipeline anterior (si había) y arranca uno nuevo con ``target``.

        No hay ningún ``await`` en el medio: si dos clientes piden un video a la
        vez, no pueden quedar dos pipelines corriendo.
        """
        if self.task is not None:
            self.task.cancel()
        source = build_source(self.target["type"], self.target["id"])
        self.task = asyncio.create_task(run_pipeline(self.analyzer, source), name="pipeline")
        self.task.add_done_callback(log_task_error)

    async def stop(self) -> None:
        """Cancela el pipeline y espera a que termine de cerrarse."""
        self.task.cancel()
        await asyncio.gather(self.task, return_exceptions=True)


async def change_video(pipeline: Pipeline, ws: WebSocket, link: str) -> None:
    """Atiende el pedido de un cliente: analizar el video de ``link``."""
    video_id = video_id_from_url(link)
    if settings.source != "youtube":
        await ws.send_json({"error": "Con la fuente simulada no se pueden elegir videos"})
    elif video_id is None:
        await ws.send_json({"error": "No es un link de un video de YouTube"})
    else:
        pipeline.target = {"type": "video", "id": video_id}
        pipeline.start()
        log.info("Analizando el video %s", video_id)
        await broadcast({"target": pipeline.target})  # todas las pestañas cambian de video


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Al arrancar el servidor, lanza el pipeline; al apagarlo, lo cancela."""
    if settings.source == "youtube":
        settings.require_youtube()  # sin API key, el servidor no arranca
    pipeline = Pipeline(SentimentAnalyzer(load_model(settings.model_name)))
    pipeline.start()
    app.state.pipeline = pipeline  # app.state: objetos compartidos por todo el servidor
    log.info("Pipeline iniciado (fuente: %s)", settings.source)
    yield
    await pipeline.stop()


app = FastAPI(lifespan=lifespan)


@app.get("/health")
def health() -> dict:
    """Estado del servidor: fuente de datos y cantidad de clientes conectados."""
    return {"status": "ok", "source": settings.source, "clients": len(clients)}


@app.websocket("/ws/metrics")
async def ws_metrics(ws: WebSocket) -> None:
    """Registra al cliente: recibe un resumen por ventana y puede pedir otro video."""
    pipeline = app.state.pipeline
    await ws.accept()
    clients.add(ws)
    log.info("Cliente conectado (%d en total)", len(clients))
    try:
        if settings.source == "youtube":
            await ws.send_json({"target": pipeline.target})  # qué se está analizando
        while True:
            link = await ws.receive_text()  # lo único que manda el cliente: links de videos
            await change_video(pipeline, ws, link)
    except WebSocketDisconnect:
        pass
    finally:
        clients.discard(ws)
        log.info("Cliente desconectado (%d en total)", len(clients))

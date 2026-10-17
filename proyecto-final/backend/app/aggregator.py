"""Resumen de cada ventana: total, hashtags, tendencias y sentimiento promedio."""
import re
import time
from collections import Counter

from .trends import TrendingTopics

# "#" seguido de letras/números/_ y que no esté pegado a una palabra (ej. "pagina#seccion").
HASHTAG_RE = re.compile(r"(?<!\w)#(\w+)")
# Palabras de 4 letras o más, sin números, que no sean parte de un hashtag.
WORD_RE = re.compile(r"(?<![#\w])[^\W\d_]{4,}")
# Palabras vacías (stopwords): muy frecuentes y sin contenido propio, como en la diapo de NLP.
STOPWORDS = {
    "para", "pero", "como", "cuando", "porque", "sobre", "entre", "desde", "hasta", "donde",
    "este", "esta", "esto", "estos", "estas", "esos", "esas", "todo", "toda", "todos", "todas",
    "nada", "algo", "cada", "mismo", "misma", "otro", "otra", "otros", "otras", "tiene",
    "tienen", "tengo", "hace", "hacer", "puede", "pueden", "está", "están", "estoy", "estar",
    "eres", "somos", "solo", "sólo", "también", "tambien", "siempre", "ahora", "aquí", "aqui",
    "así", "asi", "mucho", "mucha", "muchos", "muchas", "entonces", "luego", "después",
    "despues", "antes", "creo", "video", "videos",
    "that", "this", "with", "have", "from", "your", "what", "just", "they", "there", "about",
    "http", "https",
}
LABELS = ("positive", "neutral", "negative")


def extract_hashtags(text: str) -> list[str]:
    """Devuelve los hashtags del texto, en minúscula y sin el '#'.

    >>> extract_hashtags("Muy bueno #Python #IA!")
    ['python', 'ia']
    """
    return [tag.lower() for tag in HASHTAG_RE.findall(text)]


def extract_keywords(text: str) -> list[str]:
    """Devuelve las palabras clave del texto: en minúscula y sin palabras vacías.

    >>> extract_keywords("Excelente explicación de #Python para todos")
    ['excelente', 'explicación']
    """
    words = (word.lower() for word in WORD_RE.findall(text))
    return [word for word in words if word not in STOPWORDS]


def summarize(window: list[dict], trends: TrendingTopics) -> dict:
    """Resume una ventana de comentarios y actualiza las tendencias con sus temas."""
    tags = Counter(tag for comment in window for tag in extract_hashtags(comment["text"]))
    keywords = Counter(word for comment in window for word in extract_keywords(comment["text"]))
    # Los temas son las palabras clave y los hashtags (con "#" para distinguirlos).
    topics = keywords + Counter({f"#{tag}": count for tag, count in tags.items()})
    trends.add(topics, time.monotonic())

    n = max(len(window), 1)  # evita dividir por cero en una ventana vacía
    avg_sentiment = {label: sum(c["sentiment"][label] for c in window) / n for label in LABELS}
    return {
        "total_comments": len(window),
        "top_hashtags": tags.most_common(10),
        "trending": trends.top(10),
        "avg_sentiment": avg_sentiment,
    }

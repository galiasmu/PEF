from app.aggregator import extract_hashtags, extract_keywords, summarize
from app.trends import TrendingTopics


def comment(text, positive=1.0, neutral=0.0, negative=0.0):
    return {"text": text, "sentiment": {"positive": positive, "neutral": neutral,
                                        "negative": negative}}


def test_extract_hashtags():
    assert extract_hashtags("hola #YouTube #IA!") == ["youtube", "ia"]
    assert extract_hashtags("pagina#seccion") == []      # pegado a una palabra: no es hashtag


def test_extract_keywords_skips_stopwords_short_words_and_numbers():
    text = "Gracias por la charla, trabajo desde 2020 y para todos sirve #Python"
    assert extract_keywords(text) == ["gracias", "charla", "trabajo", "sirve"]


def test_summarize_counts_and_averages():
    window = [comment("#a #a"), comment("#b", positive=0.0, negative=1.0)]
    summary = summarize(window, TrendingTopics())

    assert summary["total_comments"] == 2
    assert summary["top_hashtags"][0] == ("a", 2)
    assert summary["trending"][0] == ("#a", 2)
    assert summary["avg_sentiment"] == {"positive": 0.5, "neutral": 0.0, "negative": 0.5}


def test_trending_includes_keywords_and_hashtags():
    window = [comment("Excelente charla sobre trabajo #ia"), comment("Muy buena charla")]
    trending = dict(summarize(window, TrendingTopics())["trending"])
    assert trending == {"charla": 2, "excelente": 1, "trabajo": 1, "buena": 1, "#ia": 1}


def test_summarize_empty_window():
    summary = summarize([], TrendingTopics())
    assert summary["total_comments"] == 0
    assert summary["avg_sentiment"]["positive"] == 0.0

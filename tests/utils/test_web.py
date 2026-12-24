from spotdl.utils.web import validate_search_term


def test_web_searchterms():
    url = "https://open.spotify.com/intl-pt/track/example"
    result = validate_search_term(url)
    assert result is True


def test_web_searchterms_several_links():
    links = "https://open.spotify.com/track/a https://open.spotify.com/playlist/b"
    assert validate_search_term(links) is True
    assert validate_search_term(links + " lil wayne") is False


def test_web_searchterms_only_spotify_links():
    assert (
        validate_search_term("http://evil.test/?://open.spotify.com/track/a") is False
    )
    assert validate_search_term("songs.spotdl") is False

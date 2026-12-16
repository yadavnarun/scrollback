"""Saved links never reach the server's own network (app.net)."""
import httpx
import pytest

from app.net import PRIVATE_URL_MESSAGE, PrivateAddress, guarded_client, is_public_host


@pytest.mark.parametrize("host", ["127.0.0.1", "10.1.2.3", "192.168.1.1", "172.17.0.1", "169.254.169.254", "::1",
                                  "[::ffff:127.0.0.1]", "localhost", "db.internal", "printer.local", "0.0.0.0"])
def test_private_hosts_are_refused(host):
    assert not is_public_host(host)


@pytest.mark.parametrize("host", ["1.1.1.1", "2606:4700:4700::1111"])
def test_public_addresses_pass(host):
    assert is_public_host(host)


def _client(handler):
    return guarded_client(transport=httpx.MockTransport(handler), follow_redirects=True)


def test_guard_blocks_direct_and_redirected_requests(monkeypatch):
    monkeypatch.delenv("ALLOW_PRIVATE_URLS", raising=False)

    def handler(request):
        if request.url.host == "1.1.1.1":
            return httpx.Response(302, headers={"location": "http://169.254.169.254/latest/meta-data/"})
        return httpx.Response(200, text="secret")

    with _client(handler) as http:
        with pytest.raises(PrivateAddress):
            http.get("http://127.0.0.1:5432/")
        with pytest.raises(PrivateAddress):  # a public page that redirects inside
            http.get("http://1.1.1.1/")


def test_opt_in_allows_private(monkeypatch):
    monkeypatch.setenv("ALLOW_PRIVATE_URLS", "true")
    with _client(lambda r: httpx.Response(200, text="ok")) as http:
        assert http.get("http://192.168.1.10/").text == "ok"


def test_web_fetcher_reports_it_plainly(monkeypatch):
    from app.pipeline.fetch import unreachable

    monkeypatch.delenv("ALLOW_PRIVATE_URLS", raising=False)
    with _client(lambda r: httpx.Response(200)) as http:
        try:
            http.get("http://10.0.0.1/")
        except PrivateAddress as e:
            assert str(unreachable(e)) == PRIVATE_URL_MESSAGE

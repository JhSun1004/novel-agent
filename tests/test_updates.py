"""Release checks use synthetic responses. No outbound connections or real preferences."""
from pathlib import Path
import json
import queue
import tempfile
import unittest
from unittest.mock import Mock, patch

from novel_agent import updates, release_channel
from novel_agent.studio import Studio
from novel_agent.update_ui import UpdatePanel

REPO="examples/fiction-app"


def sample(tag="v3.10.0"):
    return dict(tag_name=tag,html_url=f"https://github.com/{REPO}/releases/tag/{tag}",
                draft=False,prerelease=False,
                assets=[dict(name=f"novel-agent-{tag.removeprefix('v')}-windows-x64.zip",state="uploaded",
                             size=123,browser_download_url="https://example.invalid/untrusted")])


class UpdateTests(unittest.TestCase):
    def test_version_comparison(self):
        self.assertTrue(updates.parse(REPO,sample(),"3.9.9")["newer"])
        for tag in ("v3.9.9","3.10.0","v2.999.0"):
            info=updates.parse(REPO,sample(tag),"3.10.0")
            self.assertFalse(info["newer"])
            self.assertFalse(info["download"])

    def test_only_public_final(self):
        for data in [dict(sample(),draft=True),dict(sample(),prerelease=True),{},[],
                     dict(sample(),html_url="https://github.com/other/repo/releases/tag/v3.10.0"),
                     dict(sample(),assets="wrong")]+[sample(t) for t in ("v3.11","v3.12.0-rc.1","v3.0.0%00","3.0.1/../x")]:
            with self.assertRaises(ValueError):
                updates.parse(REPO,data)

    def test_ignore_untrusted_urls_and_missing_packages(self):
        info=updates.parse(REPO,sample(),"2.9.0")
        self.assertEqual(info["download"],"https://github.com/examples/fiction-app/releases/download/v3.10.0/novel-agent-3.10.0-windows-x64.zip")
        self.assertNotIn("example.invalid",str(info))
        for assets in ([],[dict(sample()["assets"][0],state="open")],[dict(sample()["assets"][0],size=0)]):
            self.assertFalse(updates.parse(REPO,dict(sample(),assets=assets),"2.9.0")["download"])

    @patch("novel_agent.updates.http.client.HTTPSConnection")
    def test_repository_validation_before_network(self,client):
        for repo in ("",None,"https://github.com/a/b","a/b/c","a/repo.git","a/..","test/name?x=y","a/b#x",
                     "../test","a\\example/test","a/b\n"):
            with self.assertRaises(ValueError):
                updates.check(repo)
        client.assert_not_called()

    @patch("novel_agent.updates.http.client.HTTPSConnection")
    def test_public_request_is_fixed(self,client):
        conn=client.return_value
        conn.getresponse.return_value.status=200
        conn.getresponse.return_value.read.return_value=json.dumps(sample()).encode()
        self.assertEqual(updates.check(REPO)["version"],"3.10.0")
        client.assert_called_once_with("api.github.com",timeout=8)
        conn.request.assert_called_once_with("GET","/repos/examples/fiction-app/releases/latest",
            headers={"Accept":"application/vnd.github+json","User-Agent":"Novel-Agent-Release-Check"})
        conn.close.assert_called_once()

    @patch("novel_agent.updates.http.client.HTTPSConnection")
    def test_unavailable_is_not_up_to_date(self,client):
        conn=client.return_value
        for status,body in ((404,b""),(403,b""),(429,b""),(302,b""),(500,b""),(200,b"{}"),
                            (200,b"no"),(200,b"x"*(updates.LIMIT+1))):
            conn.getresponse.return_value.status=status
            conn.getresponse.return_value.read.return_value=body
            with self.assertRaises(ValueError):
                updates.check(REPO)
        conn.getresponse.side_effect=TimeoutError()
        with self.assertRaises(ValueError):
            updates.check(REPO)
        self.assertEqual(conn.close.call_count,9)

    @patch.object(release_channel,"REPOSITORY","")
    def test_opt_in_is_per_repository(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(updates.desktop,"home",return_value=Path(folder)):
            self.assertEqual(updates.preferences(),("",False))
            updates.save(REPO,True)
            self.assertEqual(updates.preferences(),(REPO,True))
            with patch.object(release_channel,"REPOSITORY","other/project"):
                self.assertEqual(updates.preferences(),("other/project",False))
                with self.assertRaises(ValueError):
                    updates.save(REPO,True)
            updates.save(REPO,False)
            self.assertEqual(updates.preferences(),(REPO,False))
            (Path(folder)/"updates.json").write_text("{",encoding="utf-8")
            self.assertEqual(updates.preferences(),("",False))

    @patch("novel_agent.updates.check")
    def test_browser_can_only_read_cached_notice(self,check):
        with tempfile.TemporaryDirectory() as folder:
            app=Studio(Path(folder)/"unused.db")
            self.assertIsNone(app.request(dict(route="release-info",repo="a/b"))["release"])
            app.release=lambda:updates.parse(REPO,sample(),"2.9.0")
            self.assertEqual(app.request(dict(route="release-info"))["release"]["repo"],REPO)
            check.assert_not_called()
            self.assertFalse(list(Path(folder).iterdir()))

    def test_no_automatic_download_or_background_work_without_opt_in(self):
        ui=UpdatePanel.__new__(UpdatePanel)
        ui.root=Mock()
        ui.results=queue.Queue()
        ui.badge=Mock()
        ui.status=Mock()
        ui.dialog=None
        ui.auto=False
        ui.results.put((updates.parse(REPO,sample(),"2.9.0"),""))
        with patch("webbrowser.open") as browser:
            ui.poll()
            self.assertTrue(ui.notice["newer"])
            ui.root.after.assert_not_called()
            ui.auto=True
            ui.results.put((None,"未连接"))
            ui.poll()
            self.assertIsNone(ui.notice)
            ui.root.after.assert_called_once_with(4*60*60*1000,ui.start)
            browser.assert_not_called()

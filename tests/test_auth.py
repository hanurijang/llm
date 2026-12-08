"""Authentication failures, slash balance alias, and local key provenance."""
import io
import os
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import agent


class Authentication(unittest.TestCase):
    def setUp(self):
        self.addCleanup(setattr, agent, "API_KEY_SOURCE", agent.API_KEY_SOURCE)

    def test_http_401_does_not_reveal_response_or_retry(self):
        def reject(*args, **kwargs):
            raise urllib.error.HTTPError("https://api.deepseek.com", 401, "Unauthorized", {}, io.BytesIO(b"private-key-value"))
        with mock.patch.dict(os.environ, {"DEEPSEEK_API_KEY": "private-key-value"}, clear=True):
            with mock.patch.object(agent, "urlopen_with_retry", side_effect=reject) as opener:
                with self.assertRaises(agent.AuthenticationError) as caught:
                    agent._http_json(agent.BALANCE_URL)
                self.assertIn("llm api-info", str(caught.exception))
                self.assertNotIn("private-key-value", str(caught.exception))
                self.assertEqual(opener.call_count, 1)
                opener.reset_mock()
                with self.assertRaises(agent.AuthenticationError):
                    agent._stream_chat({"model": "test", "messages": [], "stream": True})
                self.assertEqual(opener.call_count, 1)

    def test_no_nonstream_fallback_on_auth_failure(self):
        with mock.patch.object(agent, "stream_chat", side_effect=agent.authentication_error()):
            with mock.patch.object(agent, "http_json") as fallback:
                with self.assertRaises(agent.AuthenticationError):
                    agent.complete([], None, "test", True)
                fallback.assert_not_called()

    def test_api_info_source_and_priority(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "override.env"
            path.write_text("DEEPSEEK_API_KEY=test-file-secret\n", encoding="utf-8")
            with mock.patch.dict(os.environ, {"LLM_ENV_FILE": str(path)}, clear=True):
                agent.load_dotenv(path)
                self.assertEqual(agent.API_KEY_SOURCE, str(path.resolve()))
                out = io.StringIO()
                with redirect_stdout(out):
                    self.assertEqual(agent.cmd_api_info(), 0)
                self.assertIn(str(path.resolve()), out.getvalue())
                self.assertNotIn("test-file-secret", out.getvalue())
            with mock.patch.dict(os.environ, {"LLM_ENV_FILE": str(path), "DEEPSEEK_API_KEY": "shell-secret"}, clear=True):
                agent.load_dotenv(path)
                self.assertEqual(agent.API_KEY_SOURCE, "셸 환경변수")
                self.assertEqual(os.environ["DEEPSEEK_API_KEY"], "shell-secret")
            with mock.patch.dict(os.environ, {"LLM_ENV_FILE": str(path), "DEEPSEEK_API_KEY": ""}, clear=True):
                agent.load_dotenv(path)
                self.assertEqual(agent.API_KEY_SOURCE, "셸 환경변수")
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(agent.cmd_api_info(), 1)

    def test_slash_balance_routes_without_chat(self):
        with mock.patch.object(agent, "load_dotenv"), mock.patch.object(agent, "cmd_balance", return_value=0) as balance:
            with mock.patch.object(agent, "cmd_stateless_chat") as chat:
                self.assertEqual(agent.main(["/bal"]), 0)
                balance.assert_called_once()
                chat.assert_not_called()


if __name__ == "__main__":
    unittest.main()

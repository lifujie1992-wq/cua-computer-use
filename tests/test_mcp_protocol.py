import json
import unittest

from cua_computer_use.mcp_server import McpServer


class FakeFacade:
    def list_apps(self):
        return {"apps": [{"name": "Example", "running": True}]}

    def list_windows(self):
        return {"windows": []}

    def launch_app(self, name=None, bundle_id=None, urls=None):
        return {"name": name, "bundle_id": bundle_id, "urls": urls}

    def get_app_state(self, app, screenshot_out_file=None, query=None):
        return {"app": app, "screenshot_file": screenshot_out_file, "query": query}

    def perform_secondary_action(self, app, element_index, action="press"):
        return {"app": app, "element_index": element_index, "action": action}

    def type_text(self, app, text, element_index=None, delay_ms=None):
        return {"app": app, "text": text, "element_index": element_index, "delay_ms": delay_ms}

    def set_value(self, app, element_index, value):
        return {"app": app, "element_index": element_index, "value": value}


class McpProtocolTest(unittest.TestCase):
    def setUp(self):
        self.server = McpServer(FakeFacade())

    def test_initialize(self):
        response = self.server.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        self.assertEqual(response["id"], 1)
        self.assertIn("tools", response["result"]["capabilities"])

    def test_tools_list(self):
        response = self.server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        names = [tool["name"] for tool in response["result"]["tools"]]
        self.assertIn("get_app_state", names)
        self.assertIn("type_text", names)

    def test_tools_call_returns_structured_content(self):
        response = self.server.handle(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "type_text", "arguments": {"app": "Example", "text": "hello"}},
            }
        )
        result = response["result"]
        self.assertEqual(result["structuredContent"]["text"], "hello")
        self.assertEqual(json.loads(result["content"][0]["text"])["app"], "Example")


if __name__ == "__main__":
    unittest.main()

"""Native graph is opt-in, private and reconciles without replacing credentials."""
import copy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import wk_graph as graph


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        scope = patch.object(graph, "BASE", Path(folder.name))
        scope.start()
        self.addCleanup(scope.stop)
        self.spec = {"services":{"app":{"environment":["OTHER_FLAG=true", "NEO4J_ENABLE="]}}}

    def test_without_graph(self):
        before = copy.deepcopy(self.spec)
        graph.attach(self.spec)
        self.assertEqual(self.spec, before)

    def test_attach_twice(self):
        graph.prepare()
        graph.attach(self.spec)
        once = copy.deepcopy(self.spec)
        first = (graph.BASE / "graph.env").read_text()
        graph.prepare()
        graph.attach(self.spec)
        self.assertEqual(self.spec, once)
        self.assertEqual((graph.BASE / "graph.env").read_text(), first)
        self.assertEqual((graph.BASE / "graph.env").stat().st_mode & 0o777, 0o600)
        self.assertNotIn("ports",self.spec["services"]["neo4j"])
        self.assertEqual(self.spec["services"]["app"]["environment"], ["OTHER_FLAG=true"])
        secret = first.split("NEO4J_PASSWORD=")[1].strip()
        self.assertNotIn(secret,str(self.spec))
        self.assertIn(secret,(graph.BASE / "neo4j.env").read_text())

    def test_no_rotation_if_missing(self):
        graph.prepare()
        graph.attach(self.spec)
        (graph.BASE / "graph.env").unlink()
        with self.assertRaises(ValueError):
            graph.prepare()
        with self.assertRaises(ValueError):
            graph.attach(self.spec)

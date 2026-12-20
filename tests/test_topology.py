"""Regression coverage for the unified project without accessing site data."""
from pathlib import Path
import json
import sys
import unittest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))

from app_registry import live_compose, read_apps, render
from lifecycle import FRAPPE
from wk_stack import WK_GROUP
from topology import image
from instance import names,project

class CompactDeploymentTests(unittest.TestCase):
    def setUp(self):
        self.apps = read_apps(ROOT/'apps')
        self.raw = render((ROOT/'docker/frappe/compose.yaml.in').read_text(), self.apps)
        self.spec = yaml.safe_load(live_compose(self.raw, self.apps))
        self.services = self.spec['services']

    def test_services_pinned_and_grouped(self):
        self.assertEqual(set(self.services), set(FRAPPE))
        self.assertEqual(self.spec['name'], project())
        self.assertEqual(set(WK_GROUP), {'app','frontend','postgres','redis','docreader','wk-procure','wk-skill-gate'})
        self.assertEqual(image(), self.services['backend']['image'])
        self.assertEqual(image(), self.services['frontend']['image'])
        self.assertTrue(self.services['frontend']['init'])
        self.assertEqual(self.services['frontend']['environment']['SOCKETIO'],'127.0.0.1:9000')
        self.assertNotIn('websocket',self.services['frontend']['depends_on'])
        self.assertEqual(set(self.services['backend']['depends_on']), {'redis-queue','db'})
        self.assertEqual(self.spec['networks']['frappe-net'],{'external':True,'name':names()[0]})

    def test_no_shared_eviction_or_redis_queue_data_loss(self):
        redis = self.services['redis-queue']
        self.assertIn('./state/queue:/data',redis['volumes'])
        self.assertIn('redis-cache',redis['networks']['frappe-net']['aliases'])
        script=(ROOT/'docker/frappe/redis.sh').read_text()
        self.assertIn('redis-server --appendonly yes', script)
        self.assertIn('redis-server --port 6380 --dir /tmp', script)
        self.assertIn('6380',redis['healthcheck']['test'][-1])
        self.assertNotIn('ports',redis)

    def test_role_changes_require_review(self):
        raw=yaml.safe_load(self.raw)
        raw['services']['queue-long']['command']=['changed']
        with self.assertRaises(ValueError):
            live_compose(yaml.safe_dump(raw,sort_keys=False),self.apps)

    def test_pinned_source_version(self):
        versions=json.loads((ROOT/'frameworks/versions.json').read_text())
        config=json.loads((ROOT/'config/project.example.json').read_text())['versions']
        for key,entry in versions.items():
            self.assertEqual(entry['version'],config[key].lstrip('v'))
            self.assertRegex(entry['revision'],r'^[0-9a-f]{40}$')
            self.assertRegex(entry['sha256'],r'^[0-9a-f]{64}$')
        self.assertEqual(set(versions),{'frappe','weknora'})
        from wk_stack import tags
        for service,tag in tags().items():
            self.assertTrue(tag.endswith(versions['weknora']['revision'][:12]))
            self.assertTrue((ROOT/'docker/weknora'/(service+'.Dockerfile')).is_file())

    def test_assistant_entry(self):
        src=ROOT/'apps/procurement/senyuan'
        template=(src/'www/procurement.html').read_text()
        self.assertIn('sy-weknora',template)
        self.assertNotIn('sy-knowwork',template)
        self.assertNotIn('id="sy-chat"',template)
        self.assertNotIn('knowwork',(ROOT/'compose.yaml').read_text().lower())

    def test_workspace_origin_is_exact(self):
        from wk_stack import origin
        self.assertEqual(origin('https://example.org:8080/'),'https://example.org:8080')
        for url in ('http://user@example.org','file:///tmp/no','https://example.org/path','https://example.org?token=value'):
            with self.assertRaises(ValueError):origin(url)

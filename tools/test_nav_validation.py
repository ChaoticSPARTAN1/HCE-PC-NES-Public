"""The installer data scope must never claim route-quality acceptance."""
import importlib.util
from pathlib import Path
import sys,tempfile,json,unittest
from unittest import mock
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parent/'assets'))
import check_nav as nav
class ValidationScopeTests(unittest.TestCase):
    def invoke(self,scope,data_errors=()):
        with tempfile.TemporaryDirectory() as folder:
            report=Path(folder)/'report.json'
            sample=SimpleNamespace(id=0,name='fixture')
            # No assembler exists in this synthetic fixture. Real builds check it.
            with mock.patch.object(sys,'argv',['check_nav','--scope',scope,'--report',str(report)]),mock.patch.object(nav,'BIN',Path(folder)),mock.patch.object(nav,'load_maps',return_value=[sample]),mock.patch.object(nav,'load_nav',return_value=([([(0,0)],[0],[[0]],0)],{'NAV':b'','RODATA':b''},[])),mock.patch.object(nav,'check_map',return_value=(list(data_errors),[])),mock.patch.object(nav,'run_sim',return_value=(1,200,[],0)):
                try:nav.main();code=0
                except SystemExit as exc:code=exc.code
            return code,json.loads(report.read_text())
    def test_strict_default_still_rejects_bad_routes(self):
        code,r=self.invoke('strict');self.assertEqual(code,1);self.assertFalse(r['route_quality_pass'])
    def test_data_scope_reports_bad_routes_honestly(self):
        code,r=self.invoke('data');self.assertEqual(code,0);self.assertTrue(r['data_valid']);self.assertFalse(r['route_quality_pass'])
    def test_data_scope_always_rejects_malformed_tables(self):
        code,r=self.invoke('data',['invalid node']);self.assertEqual(code,1);self.assertFalse(r['data_valid'])
if __name__=='__main__':unittest.main()

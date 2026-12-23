"""Fixed diagnostics only; no host ACL scripts, GUI, sockets or credentials."""
from contextlib import redirect_stdout
import io
import http.client
import json
from pathlib import Path
import subprocess
import tempfile
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import routing_bootstrap as bootstrap
import routing_platform as platform
import routing_installation as installation
import routing_otel_setup as otel_setup


class LauncherDiagnostics(unittest.TestCase):
    def probe(self, result=None, error=None):
        with patch.object(platform,'os',SimpleNamespace(name='nt')), \
             patch.object(platform.subprocess,'run',return_value=result,side_effect=error) as run:
            try: return platform.private(ROOT,ROOT/'scripts/Test-RoutingTelemetryAcl.ps1')
            finally:
                args,kwargs=run.call_args
                self.assertNotIn('-ExecutionPolicy',args[0]);self.assertEqual(kwargs['stdin'],subprocess.DEVNULL)

    def test_private_verdict_is_required_and_unsafe_still_refused(self):
        self.assertTrue(self.probe(SimpleNamespace(returncode=0,stdout='{"private":true}')))
        self.assertFalse(self.probe(SimpleNamespace(returncode=0,stdout='{"private":false,"reason":"other_principal_allow_rule"}')))
        for value in ('', 'not json', '{"private":true,"extra":"untrusted"}', '{"private":1}'):
            with self.subTest(value=value),self.assertRaisesRegex(ValueError,'private_state_probe_invalid_response'):
                self.probe(SimpleNamespace(returncode=0,stdout=value))

    def test_denial_timeout_and_unavailable_are_not_unsafe_acl_verdicts(self):
        failures=[(SimpleNamespace(returncode=1,stdout='',stderr='AuthorizationManager private/path secret'),None,'execution_failed'),
                  (None,subprocess.TimeoutExpired(['private/path'],5),'timeout'),
                  (None,PermissionError('private/path'),'unavailable'),
                  (SimpleNamespace(returncode=0,stdout='{"private":false,"reason":"acl_probe_unavailable"}'),None,'unavailable')]
        for result,error,code in failures:
            with self.subTest(code=code),self.assertRaisesRegex(ValueError,'^private_state_probe_'+code+'$'):
                self.probe(result,error)

    def test_slow_probe_gets_the_longer_limit_and_expiry_still_blocks(self):
        self.assertGreaterEqual(platform.PROBE_TIMEOUT_SECONDS,15)
        self.assertGreater(bootstrap.START_TIMEOUT_SECONDS,platform.PROBE_TIMEOUT_SECONDS)
        private=SimpleNamespace(returncode=0,stdout='{"private":true}')
        for probe in (lambda:platform.private(ROOT,ROOT/'scripts/Test-RoutingTelemetryAcl.ps1'),
                      lambda:otel_setup.windows_private(ROOT)):
            with patch.object(platform,'os',SimpleNamespace(name='nt')), \
                 patch.object(subprocess,'run',return_value=private) as run:
                self.assertTrue(probe())
                self.assertEqual(run.call_args.kwargs['timeout'],platform.PROBE_TIMEOUT_SECONDS)
        expired=subprocess.TimeoutExpired(['private/path'],platform.PROBE_TIMEOUT_SECONDS)
        with patch.object(subprocess,'run',side_effect=expired):
            self.assertFalse(otel_setup.windows_private(ROOT))
            with patch.object(otel_setup,'os',SimpleNamespace(name='nt')):
                self.assertFalse(otel_setup.private_permissions(ROOT,ROOT/'VERSION',ROOT))

    def test_pythonw_error_surfaces_only_fixed_code_and_hint_without_private_output(self):
        with patch.object(bootstrap.sys,'stdout',None),patch.object(bootstrap,'os',SimpleNamespace(name='nt')), \
             patch.object(bootstrap,'show_windows_error') as show:
            bootstrap.emit({'error':'private_state_probe_execution_failed','hint':'untrusted sk-private/path'})
            args=show.call_args.args
            self.assertEqual(args[0],'private_state_probe_execution_failed')
            self.assertNotIn('sk-private',json.dumps(args))
            self.assertIn('do not bypass',args[1])
            show.reset_mock();bootstrap.emit({'running':True,'private_launch_file':'private/path','token':'sk-private'})
            show.assert_not_called()
            bootstrap.emit({'error':'private/path sk-private'})
            self.assertEqual(show.call_args.args[0],'bootstrap_operation_failed')

    def test_cli_error_code_is_specific_and_never_calls_lifecycle_when_lock_check_denied(self):
        output=io.StringIO()
        with patch.object(bootstrap.installation,'lock',side_effect=ValueError('private_state_probe_execution_failed')), \
             patch.object(bootstrap,'open_dashboard') as open_dashboard,redirect_stdout(output):
            code=bootstrap.main(['open','--user-root',str(ROOT.parent/'synthetic-user')])
        self.assertEqual(code,2);open_dashboard.assert_not_called()
        self.assertEqual(json.loads(output.getvalue())['error'],'private_state_probe_execution_failed')

    def test_detached_child_preserves_only_fixed_permission_failure_codes(self):
        with tempfile.TemporaryDirectory(dir=ROOT.parent) as directory:
            paths=installation.Paths(Path(directory)/'user')
            for message,expected in [('private_state_probe_execution_failed','private_state_probe_execution_failed'),
                                     ('sk-private/path must not escape','receiver_start_failed')]:
                with patch.object(bootstrap,'build_server',side_effect=ValueError(message)):
                    self.assertEqual(bootstrap.serve(paths,'synthetic-instance'),2)
                self.assertEqual(installation.read_json(paths.service/'ready.json')['error'],expected)
                self.assertNotIn('sk-private',(paths.service/'ready.json').read_text())

    def test_parent_start_preserves_fixed_child_denial_without_network_or_real_child(self):
        with tempfile.TemporaryDirectory(dir=ROOT.parent) as directory:
            paths=installation.Paths(Path(directory)/'user')
            installed={'python':sys.executable,'port':8765,'otel_receiver':False,'revision':'synthetic'}
            def child(*args,**kwargs):
                identity=args[0][-1]
                installation.atomic(paths.service/'ready.json',installation.encoded(
                    {'instance_id':identity,'error':'private_state_probe_execution_failed'}))
                return SimpleNamespace(wait=lambda **kwargs:0)
            with patch.object(installation,'receipt',return_value=installed),patch.object(installation,'integrity',return_value=[]), \
                 patch.object(bootstrap,'controller',return_value=None),patch.object(bootstrap.socket,'socket'), \
                 patch.object(bootstrap.platform,'detached',return_value={}),patch.object(bootstrap.subprocess,'Popen',side_effect=child):
                with self.assertRaisesRegex(ValueError,'^private_state_probe_execution_failed$'):
                    bootstrap.start(paths)

    def test_stop_marker_is_removed_after_old_control_capability(self):
        order=[]
        run=SimpleNamespace(is_file=lambda:True,unlink=lambda:order.append('run'))
        cap=SimpleNamespace(unlink=lambda **kwargs:order.append('cap'))
        with patch.object(installation,'read_json',return_value={'instance_id':'owned'}):
            bootstrap.cleanup_server(SimpleNamespace(run=run,cap=cap),'owned',None)
        self.assertEqual(order,['cap','run'])

    def test_controller_only_explicit_refusal_is_stale_other_failures_stay_closed(self):
        paths=SimpleNamespace(run=SimpleNamespace(is_file=lambda:True),service=object(),helper=object(),
                              cap=SimpleNamespace(read_text=lambda **kwargs:'a'*43))
        record={'port':8765,'instance_id':'synthetic'}
        cases=[(ConnectionRefusedError(),None),(TimeoutError(),'controller_connection_timeout'),
               (PermissionError(),'controller_connection_denied'),(ConnectionResetError(),'controller_connection_reset'),
               (http.client.BadStatusLine('private data'),'controller_protocol_failed'),(OSError('private data'),'controller_connection_failed')]
        for error,expected in cases:
            with patch.object(bootstrap.platform,'private',return_value=True),patch.object(installation,'read_json',return_value=record), \
                 patch.object(bootstrap.http.client,'HTTPConnection') as connection:
                connection.return_value.request.side_effect=error
                if expected:
                    with self.assertRaisesRegex(ValueError,'^'+expected+'$'):bootstrap.controller(paths)
                else:self.assertIsNone(bootstrap.controller(paths))
                connection.assert_called_once_with('127.0.0.1',8765,timeout=3)
                self.assertEqual(connection.return_value.request.call_count,1)
                connection.return_value.close.assert_called_once()


if __name__=='__main__':unittest.main()

from apps.service.ibase_gateway.main import main as gateway_main
from apps.service.ibase_job_runner.main import main as job_runner_main
from apps.service.ibase_reconcile.main import main as reconcile_main
from apps.source.ibase_upstream.main import main as upstream_main


def test_all_entrypoints_bootstrap():
    assert upstream_main() == 0
    assert gateway_main() == 0
    assert job_runner_main() == 0
    assert reconcile_main() == 0

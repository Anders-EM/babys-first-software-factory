import unittest
from unittest import mock

from backend import environments


def fake_process(returncode, stdout="", stderr=""):
    process = mock.Mock()
    process.wait.return_value = returncode
    process.stdout.read.return_value = stdout
    process.stderr.read.return_value = stderr
    return process


@mock.patch.object(environments, "build_image")
@mock.patch.object(environments.modal.App, "lookup")
@mock.patch.object(environments.modal.Sandbox, "create")
class CreateEnvironmentTests(unittest.TestCase):
    def test_checks_out_ticket_branch_and_writes_task_via_stdin(self, create, *_):
        sandbox = create.return_value
        sandbox.exec.return_value = fake_process(0)
        job = environments.TicketJob(
            "PROJ-1", "Add login", "$(rm -rf /)", "https://example.com/r.git", "main"
        )

        result = environments.create_environment(job, setup_commands=[["git", "--version"]])

        self.assertIs(result, sandbox)
        self.assertEqual(create.call_args.kwargs["tags"], {"ticket": "PROJ-1"})
        commands = [c.args for c in sandbox.exec.call_args_list]
        self.assertEqual(
            commands,
            [
                ("git", "clone", "--depth", "1", "--branch", "main",
                 "https://example.com/r.git", environments.REPO_DIR),
                ("git", "-C", environments.REPO_DIR, "checkout", "-b", "jira/PROJ-1"),
                ("tee", environments.TASK_FILE),
                ("git", "--version"),
            ],
        )
        written = sandbox.exec.return_value.stdin.write.call_args.args[0].decode()
        self.assertIn('"description": "$(rm -rf /)"', written)
        sandbox.terminate.assert_not_called()

    def test_failed_setup_terminates_sandbox(self, create, *_):
        sandbox = create.return_value
        sandbox.exec.return_value = fake_process(1, stderr="boom")

        with self.assertRaisesRegex(environments.SetupError, "boom"):
            environments.create_environment(setup_commands=[["false"]])

        sandbox.terminate.assert_called_once()


class TerminateEnvironmentTests(unittest.TestCase):
    @mock.patch.object(environments.modal.Sandbox, "from_id")
    def test_terminates_by_id(self, from_id):
        environments.terminate_environment("sb-123")

        from_id.assert_called_once_with("sb-123")
        from_id.return_value.terminate.assert_called_once()


if __name__ == "__main__":
    unittest.main()

"""CLI commands, run through Typer's test runner against a throwaway database."""

from pathlib import Path

import pytest
from typer.testing import CliRunner

from ledgerly.cli import app
from ledgerly.db import configure_engine

runner = CliRunner()
EMAIL = "cli@example.com"


@pytest.fixture
def cli_db(tmp_path: Path) -> Path:
    # Each command calls asyncio.run, so use an unpooled engine that is safe across event loops.
    configure_engine(f"sqlite+aiosqlite:///{tmp_path / 'cli.db'}", pooled=False)
    assert runner.invoke(app, ["init-db"]).exit_code == 0
    result = runner.invoke(
        app, ["create-user", EMAIL, "--name", "Cli"], input="a-long-password\na-long-password\n"
    )
    assert result.exit_code == 0, result.output
    assert runner.invoke(app, ["add-account", EMAIL, "Main"]).exit_code == 0
    return tmp_path


def test_import_report_and_ask(cli_db: Path) -> None:
    statement = cli_db / "statement.csv"
    statement.write_text(
        "Date,Description,Amount\n2027-05-01,ACME PAYROLL,3000\n2027-05-03,TESCO 22,-80.50\n",
        encoding="utf-8",
    )
    result = runner.invoke(app, ["import", EMAIL, "1", str(statement)])
    assert "Imported 2" in result.output

    result = runner.invoke(app, ["report", EMAIL, "--month", "2027-05"])
    assert "Groceries" in result.output and "3,000.00" in result.output

    result = runner.invoke(app, ["ask", EMAIL, "how much did I spend on groceries in May 2027?"])
    assert "80.50" in result.output


def test_export(cli_db: Path) -> None:
    statement = cli_db / "s.csv"
    statement.write_text("Date,Description,Amount\n2027-05-01,Lunch,-9.00\n", encoding="utf-8")
    runner.invoke(app, ["import", EMAIL, "1", str(statement)])
    out = cli_db / "out.csv"
    result = runner.invoke(app, ["export", EMAIL, str(out), "--year", "2027"])
    assert "Wrote 1" in result.output
    assert out.read_text(encoding="utf-8").splitlines()[1].startswith("2027-05-01,Lunch")


def test_unknown_user(cli_db: Path) -> None:
    result = runner.invoke(app, ["report", "nobody@example.com"])
    assert result.exit_code == 1


def test_bad_csv(cli_db: Path) -> None:
    bad = cli_db / "bad.csv"
    bad.write_text("nothing useful\n", encoding="utf-8")
    assert runner.invoke(app, ["import", EMAIL, "1", str(bad)]).exit_code == 1


def test_seed_demo(cli_db: Path) -> None:
    result = runner.invoke(app, ["seed-demo", "--months", "2"])
    assert result.exit_code == 0, result.output
    result = runner.invoke(app, ["detect-recurring", "demo@ledgerly.dev"])
    assert "new recurring payments" in result.output

"""Tests for agent-team-state. Stdlib unittest only."""
import os
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from agent_team_state.render import render  # noqa: E402
from agent_team_state.schema import ValidationError, validate  # noqa: E402
from agent_team_state.store import MAX_ROWS, CapacityError, OwnershipError, Store  # noqa: E402
from agent_team_state.verify import verify  # noqa: E402

AS_OF = date(2026, 12, 11)
FACT = os.path.join(ROOT, "bin", "fact")


def event(**over):
    ev = {"id": "evt-000001", "ts": "2026-12-11T17:00:00Z", "event_date": "2026-12-10", "type": "fact_set",
          "key": "note.sample", "actor": "ops-agent", "status": "recorded", "value": "sample",
          "evidence": "msg-1001"}
    ev.update(over)
    return ev


def seed(store):
    """Anonymized state behind the five real failure patterns."""
    store.append(key="outreach.northwind-intro", type="fact_set", actor="outreach-agent", status="drafted",
                 event_date="2026-12-08", target="Northwind Traders", evidence="drafts/northwind-intro.md")
    store.append(key="application.city-grant", type="application_submitted", actor="apps-agent",
                 status="submitted", event_date="2026-12-08", target="City grant", evidence="msg-4471")
    store.append(key="application.contoso-cold", type="application_submitted", actor="apps-agent",
                 status="submitted", event_date="2026-12-09", target="Contoso partner program (cold)",
                 evidence="https://example.com/contoso/confirm/8812")
    store.append(key="payment.print-shop-invoice", type="payment_draft", actor="finance-agent", status="drafted",
                 event_date="2026-12-10", due_date="2026-12-15", value="invoice 1042", evidence="draft-7f3a91")
    store.append(key="commit.v1-release", type="fact_set", actor="code-agent", status="merged",
                 event_date="2026-12-11", commit_sha="3f9c2ab7d1e04c55", value="v1 release",
                 evidence="3f9c2ab7d1e04c55")


class TempStateCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store = Store(self._tmp.name)


class SchemaTests(unittest.TestCase):
    def test_concrete_evidence_kinds_pass(self):
        for evidence in ('"Ship it, thanks"', "msg-1001", "<abc@example.com>", "notes/call.md",
                         "https://example.com/x", "3f9c2ab"):
            validate(event(evidence=evidence))

    def test_missing_or_vague_evidence_is_rejected(self):
        for evidence in ("", "   ", "done, trust me", "see chat", "confirmed"):
            with self.assertRaises(ValidationError, msg=evidence):
                validate(event(evidence=evidence))

    def test_plan_status_is_rejected_on_any_event(self):
        for status in ("planned", "pending", "scheduled", "todo"):
            with self.assertRaises(ValidationError):
                validate(event(status=status))

    def test_plan_phrasing_is_rejected_on_outcome_events(self):
        for kind, status in (("outreach_sent", "sent"), ("application_submitted", "submitted"),
                             ("decision_set", "decided")):
            for text in ("will send Monday", "planning to submit", "going to decide", "TBD", "drafted to send"):
                with self.assertRaises(ValidationError, msg=(kind, text)):
                    validate(event(type=kind, status=status, value=text))

    def test_outcome_events_require_outcome_status(self):
        with self.assertRaises(ValidationError):
            validate(event(type="outreach_sent", status="drafted"))
        validate(event(type="outreach_sent", status="sent"))

    def test_payment_draft_needs_draft_artifact_and_keeps_due_date_separate(self):
        with self.assertRaises(ValidationError):
            validate(event(type="payment_draft", status="drafted", evidence='"drafted the invoice today"'))
        ev = validate(event(type="payment_draft", status="drafted", evidence="draft-7f3a91", due_date="2026-12-15"))
        self.assertNotEqual(ev["event_date"], ev["due_date"])

    def test_dates_must_be_exact(self):
        for bad in ("Dec 8", "2026-12-8", "~2026-12-08", "2026-02-30"):
            with self.assertRaises(ValidationError):
                validate(event(event_date=bad))


class StoreTests(TempStateCase):
    def test_append_only_log_with_sequential_ids(self):
        seed(self.store)
        events = self.store.events()
        self.assertEqual([e["id"] for e in events], [f"evt-{i:06d}" for i in range(1, 6)])
        self.store.append(key="outreach.northwind-intro", type="outreach_sent", actor="outreach-agent",
                          status="sent", event_date="2026-12-11", target="Northwind Traders", evidence="msg-5001")
        self.assertEqual(self.store.events()[:5], events)
        self.assertEqual(self.store.current()["outreach.northwind-intro"]["status"], "sent")

    def test_single_writer_per_key(self):
        seed(self.store)
        with self.assertRaises(OwnershipError):
            self.store.append(key="outreach.northwind-intro", type="fact_set", actor="code-agent",
                              status="drafted", event_date="2026-12-11", value="x", evidence="msg-1")

    def test_invalid_event_never_reaches_log(self):
        with self.assertRaises(ValidationError):
            self.store.append(key="note.x", type="fact_set", actor="a", status="done", event_date="2026-12-11",
                              value="x", evidence="trust me")
        self.assertEqual(self.store.events(), [])

    def test_facts_md_is_read_only_generated_and_capped_below_40_rows(self):
        for i in range(MAX_ROWS):
            self.store.append(key=f"note.k{i:02d}", type="fact_set", actor="a", status="recorded",
                              event_date="2026-12-11", value=str(i), evidence="msg-1")
        mode = stat.S_IMODE(os.stat(self.store.facts_path).st_mode)
        self.assertEqual(mode, 0o444)
        with open(self.store.facts_path) as fh:
            text = fh.read()
        self.assertIn("DO NOT EDIT", text)
        self.assertEqual(text.count("| note.k"), 39)
        with self.assertRaises(CapacityError):
            self.store.append(key="note.k39", type="fact_set", actor="a", status="recorded",
                              event_date="2026-12-11", value="x", evidence="msg-1")
        self.store.append(key="note.k00", type="fact_set", actor="a", status="updated",
                          event_date="2026-12-11", value="y", evidence="msg-2")

    def test_writer_waits_for_flock(self):
        done = threading.Event()

        def write():
            self.store.append(key="note.locked", type="fact_set", actor="a", status="recorded",
                              event_date="2026-12-11", value="x", evidence="msg-1")
            done.set()

        with self.store.lock():
            worker = threading.Thread(target=write)
            worker.start()
            self.assertFalse(done.wait(0.3), "append must block while another holder has the lock")
        worker.join(5)
        self.assertTrue(done.is_set())


class VerifyTests(TempStateCase):
    def setUp(self):
        super().setUp()
        seed(self.store)
        self.events = self.store.events()
        self.block = render(self.store.current(), AS_OF)

    def check(self, report):
        return verify(report, self.events, AS_OF)

    def assertBlocked(self, report, needle):
        errors = self.check(report)
        self.assertTrue(errors, "verify must fail closed")
        self.assertTrue(any(needle in e for e in errors), errors)

    def test_pattern1_false_sent_and_stale_day_count(self):
        report = "- outreach.northwind-intro sent 8d ago.\n" + self.block
        self.assertBlocked(report, "status 'sent' disagrees with canonical drafted")
        self.assertBlocked(report, "day count '8d' disagrees with canonical 3d")

    def test_pattern1_stale_block_is_blocked(self):
        stale = render(self.store.current(), date(2026, 12, 16)).replace("2026-12-16", "2026-12-11")
        self.assertBlocked(stale, "canonical row 'outreach.northwind-intro' modified")

    def test_pattern2_approximate_date(self):
        for text in ("~Dec 8-9", "~2026-12-08", "around Dec 8", "Dec 8-9", "approx 2026-12-08"):
            self.assertBlocked(f"- application.city-grant submitted {text}.\n" + self.block, "approximate date")

    def test_pattern3_due_date_substituted_for_draft_date(self):
        self.assertBlocked("- payment.print-shop-invoice drafted 2026-12-15.\n" + self.block,
                           "is the due_date of 'payment.print-shop-invoice', not its event_date (2026-12-10)")

    def test_pattern4_missed_cold_application_entry(self):
        report = "\n".join(line for line in self.block.splitlines() if "contoso-cold" not in line)
        self.assertBlocked(report, "missing canonical entry 'application.contoso-cold'")

    def test_pattern5_wrong_commit_sha(self):
        self.assertBlocked("- commit.v1-release merged at 9e1d4b7.\n" + self.block, "commit SHA 9e1d4b7 not recorded")

    def test_missing_block_and_wrong_as_of_fail(self):
        self.assertBlocked("All good this week.", "canonical block missing")
        self.assertBlocked(render(self.store.current(), date(2026, 12, 12)), "does not match --as-of")

    def test_exact_rendered_report_passes(self):
        self.assertEqual(self.check(self.block), [])

    def test_prose_consistent_with_block_passes(self):
        prose = ("Status as of 2026-12-11.\n"
                 "- outreach.northwind-intro is drafted, not sent (2026-12-08, 3d).\n"
                 "- payment.print-shop-invoice drafted 2026-12-10, due 2026-12-15.\n"
                 "- commit.v1-release merged at 3f9c2ab.\n")
        self.assertEqual(self.check(prose + self.block), [])


class CliTests(TempStateCase):
    def fact(self, *args, stdin=None):
        env = dict(os.environ, AGENT_TEAM_STATE_DIR=self.store.dir)
        return subprocess.run([sys.executable, FACT, *args], input=stdin, capture_output=True, text=True, env=env)

    def test_end_to_end(self):
        self.assertEqual(self.fact("init").returncode, 0)
        out = self.fact("set", "decision.weekly-sync", "--type", "decision_set", "--actor", "ops-agent",
                        "--status", "decided", "--event-date", "2026-12-07", "--value", "Tuesdays",
                        "--evidence", '"Move the sync to Tuesdays."')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("evt-000001", out.stdout)
        self.assertIn("status: decided", self.fact("get", "decision.weekly-sync").stdout)
        self.assertEqual(self.fact("get", "missing.key").returncode, 1)
        self.assertIn("| decision.weekly-sync |", self.fact("list").stdout)

        block = self.fact("render", "--as-of", "2026-12-11").stdout
        self.assertIn("| 4d |", block)
        ok = self.fact("verify", "--as-of", "2026-12-11", stdin=block)
        self.assertEqual(ok.returncode, 0, ok.stdout)
        bad = self.fact("verify", "--as-of", "2026-12-11", stdin="decision.weekly-sync decided ~Dec 6\n" + block)
        self.assertEqual(bad.returncode, 1)
        self.assertIn("FAIL", bad.stdout)

        theft = self.fact("set", "decision.weekly-sync", "--type", "decision_set", "--actor", "other-agent",
                          "--status", "decided", "--event-date", "2026-12-11", "--value", "Fridays",
                          "--evidence", "msg-9")
        self.assertEqual(theft.returncode, 2)
        self.assertIn("owned by 'ops-agent'", theft.stderr)

    def test_state_dir_flag(self):
        out = self.fact("list", "--state-dir", self.store.dir)
        self.assertEqual(out.returncode, 0, out.stderr)


if __name__ == "__main__":
    unittest.main()

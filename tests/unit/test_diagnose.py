"""`game diagnose` (DESIGN 11.2, 11.3): every signature in data/signatures.json against its fixture log
tests/fixtures/logs/signature-<id>.log, the one proposed change, and the loop's rules: nothing while a change
is pending, tried changes are skipped, after 5 undone changes or an empty ladder the recipe becomes
not-working, and no signature ever proposes a bypass, Microsoft's media DLLs or a Steam downgrade."""

from __future__ import annotations

import glob
import json
import os
import re
import unittest

from tests.unit.gamekit import GAME, GPTK_ENGINE, GameWorld, fixture, write_run

from gameport import bottle, changes, diagnose, layout, ledger, recipe, settings, signatures
from gameport.errors import GameportError

FIXTURES = os.path.join(os.path.dirname(__file__), "..", "fixtures", "logs")
GPTK = layout.split_engine_id(GPTK_ENGINE)[1]
ALLOWED_VERBS = {"vcrun2022", "d3dcompiler_47", "corefonts", "cjkfonts"}


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.w = GameWorld(self)
        self.w.system()

    def run_fixture(self, name: str) -> dict:
        write_run(self.w, fixture(name))
        return diagnose.diagnose(self.w.ctx, GAME)

    def set_bottle(self, key: str, value: str) -> None:
        record = self.w.record(GAME)
        name, spec = settings.key_spec(key)
        bottle.save(self.w.state, settings.with_value(record, name, spec, value))

    def check(self, name: str, kind: str, command: str | None = None) -> dict:
        result = self.run_fixture(name)
        self.assertTrue(result["matched"], result)
        self.assertEqual(result["matched"][0]["id"], name)
        self.assertTrue(result["matched"][0]["evidence"] or name in FACT_ONLY, result["matched"][0])
        proposal = result["proposed_change"]
        self.assertIsNotNone(proposal, result)
        self.assertEqual((proposal["signature"], proposal["kind"]), (name, kind))
        if command is not None:
            self.assertEqual(proposal["command"], command)
        return result


FACT_ONLY = {
    "gatekeeper-block",
    "anti-cheat-exit",
    "steam-required",
    "d3dmetal-not-loaded",
    "metal-validation-assert",
    "first-run-translation",
    "no-window",
}


class SignatureTest(Base):
    def test_signature_rosetta_missing(self) -> None:
        result = self.check("rosetta-missing", "user", "./setup")
        self.assertEqual(result["proposed_change"]["code"], "NEEDS_ROSETTA_LICENSE")

    def test_signature_gatekeeper_block(self) -> None:
        self.check("gatekeeper-block", "command", "gameport runtime verify winecx-gptk-4.8.3 --repair")

    def test_signature_msync_mismatch(self) -> None:
        self.check("msync-mismatch", "command", f"gameport game stop {GAME} --force")

    def test_signature_dll_init_failed(self) -> None:
        self.check("dll-init-failed", "command", "gameport runtime list")

    def test_signature_unwind_unsupported(self) -> None:
        self.check("unwind-unsupported", "command", "gameport runtime list")

    def test_signature_gptk_dlopen(self) -> None:
        self.check("gptk-dlopen", "command", f"gameport gptk verify {GPTK} --repair")

    def test_signature_anti_cheat_exit(self) -> None:
        result = self.check("anti-cheat-exit", "stop")
        self.assertIn("no way around it", result["proposed_change"]["text"])
        self.assertEqual(recipe.load(self.w.root, GAME)["status"], "not-working")
        self.assertIsNotNone(result["stop"])

    def test_signature_steam_required(self) -> None:
        self.check("steam-required", "store", "gameport store steam status")

    def test_signature_missing_dll(self) -> None:
        result = self.check("missing-dll", "deps", f"gameport game deps {GAME} add vcrun2022")
        self.assertIn("VCRUNTIME140.dll", result["matched"][0]["evidence"][0])

    def test_signature_clr_no_mono(self) -> None:
        self.check("clr-no-mono", "command", "gameport runtime verify winecx-gptk-4.8.3 --deep")

    def test_signature_delayload_disabled(self) -> None:
        self.set_bottle("dll_overrides.d3d12", "")
        self.check("delayload-disabled", "unset", f"gameport game unset {GAME} dll_overrides.d3d12")

    def test_signature_d3dmetal_fatal(self) -> None:
        self.check("d3dmetal-fatal", "set", f"gameport game set {GAME} d3dmetal.metal4=off")

    def test_signature_d3dm_no_drawable(self) -> None:
        windowed = "'launch.args=-screen-fullscreen 0 -screen-width 1280 -screen-height 720'"
        self.check("d3dm-no-drawable", "set", f"gameport game set {GAME} {windowed}")

    def test_signature_wined3d_no_d3d11(self) -> None:
        self.check("wined3d-no-d3d11", "set", f"gameport game set {GAME} backend=d3dmetal")

    def test_signature_proxy_dll_native(self) -> None:
        self.check("proxy-dll-native", "set", f"gameport game set {GAME} dll_overrides.d3d11=b")

    def test_signature_d3dmetal_not_loaded(self) -> None:
        self.check("d3dmetal-not-loaded", "command", f"gameport gptk verify {GPTK} --repair")

    def test_signature_mic_denied(self) -> None:
        result = self.check("mic-denied", "user")
        self.assertIn("Privacy & Security > Microphone", result["proposed_change"]["text"])

    def test_signature_metal_validation_assert(self) -> None:
        self.set_bottle("debug.metal_validation", "on")
        self.check("metal-validation-assert", "set", f"gameport game set {GAME} debug.metal_validation=off")

    def test_signature_media_decoder_missing(self) -> None:
        self.check("media-decoder-missing", "command", "gameport runtime verify winecx-gptk-4.8.3 --deep")

    def test_signature_unity_null_shared_handle(self) -> None:
        self.check("unity-null-shared-handle", "set", f"gameport game set {GAME} backend=d3dmetal")

    def test_signature_mf_media_source_unimplemented(self) -> None:
        self.check(
            "mf-media-source-unimplemented", "command", f"gameport selftest media --engine {GPTK_ENGINE}"
        )

    def test_signature_video_decode_missing(self) -> None:
        self.check("video-decode-missing", "command", f"gameport selftest media --engine {GPTK_ENGINE}")

    def test_signature_first_run_translation(self) -> None:
        result = self.check("first-run-translation", "wait")
        self.assertIn("about 2 minutes", result["proposed_change"]["text"])

    def test_signature_no_window(self) -> None:
        windowed = "'launch.args=-screen-fullscreen 0 -screen-width 1280 -screen-height 720'"
        self.check("no-window", "set", f"gameport game set {GAME} {windowed}")

    def test_signature_steam_webhelper_loop(self) -> None:
        self.check("steam-webhelper-loop", "store", "gameport store steam start")

    def test_signature_steam_tos_assert(self) -> None:
        self.check("steam-tos-assert", "stop")

    def test_signature_unity_enlighten_tail(self) -> None:
        result = self.run_fixture("unity-enlighten-tail")
        self.assertEqual(result["matched"], [], "an anti-signature is never a failure")
        self.assertEqual([n["id"] for n in result["notes"]], ["unity-enlighten-tail"])
        self.assertIn("no known failure signature matched", result["good"])


class LoopTest(Base):
    def test_nothing_is_proposed_while_a_change_waits(self) -> None:
        changes.set_value(self.w.ctx, GAME, "hud.enabled", "on")
        result = self.run_fixture("d3dmetal-fatal")
        self.assertIsNone(result["proposed_change"])
        self.assertEqual(result["pending"]["key"], "hud.enabled")

    def test_an_undone_change_is_not_proposed_again(self) -> None:
        first = self.run_fixture("d3dmetal-fatal")["proposed_change"]
        changes.set_value(self.w.ctx, GAME, first["key"], first["value"])
        changes.undo_last(self.w.ctx, GAME)
        second = self.run_fixture("d3dmetal-fatal")["proposed_change"]
        self.assertEqual((second["key"], second["value"]), ("engine", "winecx-gptk-4.8.3+none"))
        self.assertEqual(second["command"], f"gameport game set {GAME} engine=winecx-gptk-4.8.3+none")

    def test_a_check_is_proposed_once_per_run(self) -> None:
        self.assertEqual(self.run_fixture("gptk-dlopen")["proposed_change"]["kind"], "command")
        again = diagnose.diagnose(self.w.ctx, GAME)
        self.assertEqual(again["proposed_change"]["kind"], "command", "the same run gives the same answer")
        later = self.run_fixture("gptk-dlopen")
        self.assertIsNone(later["proposed_change"])
        self.assertEqual(later["stop"]["reason"], "no known change is left to try")
        doc = recipe.load(self.w.root, GAME)
        self.assertEqual((doc["status"], doc["history"][-1]["result"]), ("not-working", "not-working"))
        self.assertTrue(later["stop"]["routes"])

    def test_an_unmapped_library_is_a_user_step_once(self) -> None:
        files = fixture("missing-dll")
        files["wine.log"] = files["wine.log"].replace("VCRUNTIME140.dll", "physx3_x64.dll")
        write_run(self.w, files)
        first = diagnose.diagnose(self.w.ctx, GAME)["proposed_change"]
        self.assertEqual(first["kind"], "user")
        self.assertIn("physx3_x64.dll", first["text"])
        write_run(self.w, files)
        later = diagnose.diagnose(self.w.ctx, GAME)
        self.assertIsNone(later["proposed_change"])
        self.assertIsNotNone(later["stop"])

    def test_stop_after_five_undone_changes(self) -> None:
        for value in ("on", "off", "on", "off", "on"):
            changes.set_value(
                self.w.ctx, GAME, "debug.metal_validation", "shaders" if value == "on" else "on"
            )
            changes.undo_last(self.w.ctx, GAME)
        self.assertEqual(ledger.rejected(self.w.state, GAME), 5)
        result = self.run_fixture("d3dmetal-fatal")
        self.assertIsNone(result["proposed_change"])
        self.assertIn("5 changes", result["stop"]["reason"])
        self.assertIn(result["evidence"], result["message"])

    def test_fallback_asks_for_a_diagnose_launch_then_the_offered_fix(self) -> None:
        recipe.update(
            self.w.state,
            GAME,
            lambda doc: doc["fixes"].append(
                {
                    "id": "intro-aside",
                    "op": "move-aside",
                    "from_glob": "Demo Game_Data/**/*.mp4",
                    "applied": False,
                    "files": [],
                    "reason": "intro videos",
                    "offer_on": ["black-screen"],
                    "source": None,
                }
            ),
        )
        plain = json.loads(fixture("unity-enlighten-tail")["launch.json"])
        plain.update(mode="plain", diagnose=False)
        write_run(self.w, {"launch.json": json.dumps(plain)})
        first = diagnose.diagnose(self.w.ctx, GAME)["proposed_change"]
        self.assertEqual(first["command"], f"gameport game launch {GAME} --test --diagnose")
        second = self.run_fixture("unity-enlighten-tail")["proposed_change"]
        self.assertEqual((second["kind"], second["fix"]), ("fix", "intro-aside"))
        self.assertEqual(second["command"], f"gameport game fix {GAME} apply intro-aside")

    def test_the_proof_level_of_a_game_launch(self) -> None:
        """A game proven by D3DMetal in vmmap alone is not called "both proof signals"; one whose engine log
        names another adapter is unproven for that reason; a run from before the levels keeps its meaning."""
        base = json.loads(fixture("unity-enlighten-tail")["launch.json"])
        mapped = {"d3dmetal_images": ["/x/D3DMetal.framework/Versions/A/D3DMetal"], "pids": [70001]}
        runs = {
            "images": {**mapped, "images": True, "adapter": None, "level": "images", "proven": True},
            "other": {**mapped, "images": True, "adapter": False, "level": None, "proven": False},
            "older": {**mapped, "adapter": "AMD Compatibility Mode", "signals": 2, "proven": True},
        }
        found = {}
        for name, proof in runs.items():
            write_run(self.w, {"launch.json": json.dumps({**base, "proof": proof})})
            found[name] = diagnose.diagnose(self.w.ctx, GAME)
        both = "D3DMetal rendered: both proof signals"
        self.assertNotIn(both, found["images"]["good"])
        self.assertIn("D3DMetal rendered: it is mapped in the game", " ".join(found["images"]["good"]))
        self.assertIn("D3DMetal was loaded in the game", found["other"]["good"])
        self.assertFalse([g for g in found["other"]["good"] if g.startswith("D3DMetal rendered")])
        other = "D3DMetal is not proven: the engine log names another adapter"
        self.assertTrue(found["other"]["symptom"].endswith(other), found["other"]["symptom"])
        self.assertIn(both, found["older"]["good"])
        facts = signatures.facts({"proof": runs["older"]})
        self.assertEqual((facts["proof_level"], facts["d3dmetal_adapter"]), ("two-signal", None))

    def test_without_a_launch_it_is_not_found(self) -> None:
        with self.assertRaises(GameportError) as caught:
            diagnose.diagnose(self.w.ctx, GAME)
        self.assertEqual(caught.exception.code, 93)
        self.assertIn("--test --diagnose", caught.exception.next_step_dict()["command"])

    def test_through_the_cli(self) -> None:
        write_run(self.w, fixture("proxy-dll-native"))
        code, env, _ = self.w.cli("--json", "game", "diagnose", GAME)
        self.assertEqual(code, 0, env)
        data = env["data"]
        self.assertEqual(data["matched"][0]["id"], "proxy-dll-native")
        self.assertEqual(env["next_step"]["command"], f"gameport game set {GAME} dll_overrides.d3d11=b")
        self.assertIn("symptom", data)


class UnwatchedTest(unittest.TestCase):
    def test_a_running_launcher_or_plain_launch_was_not_watched(self) -> None:
        for mode in ("launcher", "plain"):
            launch = {"mode": mode, "window": None}
            text = diagnose.symptom(launch, signatures.facts(launch))
            self.assertTrue(text.startswith("the last launch was not watched"), (mode, text))


class DataTest(unittest.TestCase):
    def test_every_signature_has_a_fixture_and_a_test(self) -> None:
        ids = [s["id"] for s in signatures.load()["signatures"]]
        self.assertEqual(len(ids), len(set(ids)))
        found = glob.glob(os.path.join(FIXTURES, "signature-*.log"))
        names = {os.path.basename(p)[len("signature-") : -len(".log")] for p in found}
        self.assertEqual(set(ids), names)
        for name in ids:
            self.assertTrue(hasattr(SignatureTest, "test_signature_" + name.replace("-", "_")), name)

    def test_ids_avoid_the_scanned_words(self) -> None:
        with open(signatures.FILE, encoding="utf-8") as handle:
            text = handle.read()
        self.assertIsNone(re.search(r"(?i)stub|placeholder|fixme", text))

    def test_ladders_never_propose_bypasses_media_dlls_or_downgrades(self) -> None:
        data = signatures.load()
        steps = [step for s in data["signatures"] for step in s["ladder"]] + data["fallback"]
        for step in steps:
            text = json.dumps(step).lower()
            for word in (
                "crack",
                "mfplat.dll",
                "mf-install",
                "winetricks mf",
                "dxsetup",
                "downgrade",
                "bypass",
            ):
                self.assertNotIn(word, text, step)
            if step["kind"] == "deps" and not step["verb"].startswith("{"):
                self.assertIn(step["verb"], ALLOWED_VERBS)
            if step["kind"] in ("set", "unset") and "{" not in step["key"]:
                settings.key_spec(step["key"])
        for signature in data["signatures"]:
            self.assertTrue(set(signature.get("verbs", {}).values()) <= ALLOWED_VERBS)
            self.assertTrue(signature["facts"], signature["id"])
            self.assertIn(signature["basis"], ("measured", "documented", "inference"))


if __name__ == "__main__":
    unittest.main()

# Thin wrappers: tools/verify.sh works without make. The untracked local.mk may export settings for
# tools/verify-hw.sh (for example an end-to-end game path); it is never committed.
-include local.mk

.PHONY: verify verify-hw tools lint unit stage0 skills docs scans testprogs

verify:
	@/bin/sh tools/verify.sh
verify-hw:
	@if [ -f tools/verify-hw.sh ]; then exec /bin/sh tools/verify-hw.sh; else echo 'make verify-hw: tools/verify-hw.sh is missing (the Tier B hardware checks are not written yet)' >&2; exit 1; fi
tools:
	@/bin/sh tools/verify.sh tools
lint:
	@/bin/sh tools/verify.sh lint
unit:
	@/bin/sh tools/verify.sh unit
stage0:
	@/bin/sh tools/verify.sh stage0
skills:
	@/bin/sh tools/verify.sh skills
docs:
	@/bin/sh tools/verify.sh docs
scans:
	@/bin/sh tools/verify.sh scans
testprogs:
	@/bin/sh tools/verify.sh testprogs

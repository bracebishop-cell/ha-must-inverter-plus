# Windows installer for Plus releases

Keep exactly one compatible standalone installer here. When updating Bridge, replace the previous executable with the versioned Setup.exe and regenerate SHA256SUMS using `sha256sum MUST-Bridge-*-Setup.exe > SHA256SUMS`. Commit both before tagging Plus.

The integration release workflow includes the verified installer in every new Plus release. The attach-bridge workflow handles manually published releases and Bridge-only updates when SHA256SUMS changes. It also accepts a release tag for manual recovery. Check the uploaded file against the original. The unsigned installer stays outside the Home Assistant component.

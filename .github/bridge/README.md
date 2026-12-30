# Windows installer for Plus releases

Keep exactly one compatible standalone installer here. When updating Bridge, replace the previous executable with the versioned Setup.exe and regenerate SHA256SUMS using `sha256sum MUST-Bridge-*-Setup.exe > SHA256SUMS`. Commit both before tagging Plus.

The attach-bridge workflow handles published releases and main branch pushes of versioned release workflows. For other publishers using GITHUB_TOKEN, dispatch Attach Windows Bridge installer with the release tag. Confirm that the asset download verification passes. The installer is unsigned and separate from the Home Assistant component.

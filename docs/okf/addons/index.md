# Addon layer

* [Addon system](addon-system.md) - how the application-sets chart renders one ApplicationSet per addon, value layering, targeting, sharp edges.
* [Addon inventory](addon-inventory.md) - every addon across environments, cluster-roles, and cluster overrides.
* [Bazarr](bazarr.md) - subtitle manager reading Sonarr/Radarr, writing external subtitles from OpenSubtitles.com next to the media.
* [Tracearr](tracearr.md) - Plex/Jellyfin watch history and stream monitoring with its own TimescaleDB and Redis; replaces Tautulli on Tower.
* [Hermes Agent](hermes.md) - Nous Research's Hermes Agent on the Pi 5 worker, Anthropic API, state on local NVMe.
* [configarr](configarr.md) - the daily CronJob that reconciles Sonarr/Radarr custom formats and quality profiles from the TRaSH-Guides.
* [JellyPlex-Watched](jellyplex-watched.md) - the hourly CronJob syncing watched/in-progress state between Plex (boboysdadda) and Jellyfin (root).
* [Terrakube](terrakube.md) - OpenTofu runs for IntegratnIO/infrastructure, authentik sign-in via Dex, state in R2, 1Password via a read-only Connect token.

# Delivery targets

Declare the row before starting the mastering loop. Integrated loudness is
ITU-R BS.1770 gated (BS.1770-5, 2023 revision). True peak is dBTP. The
source column names the primary source for that row — numbers without a
primary source are labeled community default.

| Target | Integrated loudness | True peak | Notes | Source |
|---|---|---|---|---|
| Streaming (Spotify default preset) | -14 LUFS | <= -1 dBTP; <= -2 dBTP when pushed louder than -14 LUFS | Spotify normalizes playback to this level; pushing hotter buys no loudness, only lost dynamics | Spotify, "Loudness normalization" article (support.spotify.com) |
| Streaming listener presets | Loud -11 / Normal -14 / Quiet -19 LUFS (measured values, widely corroborated; the current Spotify article names the settings without publishing numbers) | per row above | The listener picks the preset; the master only needs to sit at the delivery level | Spotify settings (values community-corroborated; historically Spotify-published) |
| Broadcast (EBU region) | -23 LUFS target; +/-1.0 LU permitted where attaining it is not practical (e.g. live); +/-0.2 LU measurement/QC allowance | <= -1 dBTP | EBU mode metering per Tech 3341; tolerances per the current R 128 (V5, Nov 2023 - the old +/-0.5 LU figure dates to V3/2014) | EBU R 128 V5 (loudness normalisation) |
| Measurement algorithm | n/a (gating: relative + absolute) | n/a | All rows measure with gated integrated loudness, LRA, and true peak | ITU-R BS.1770-5 (2023) |
| YouTube | no published LUFS target | none published | Secondary: deliver to the streaming row and label the choice secondary — YouTube normalizes internally without a published number | Absence of a published YouTube target; streaming row applied as default |
| Apple Music / Apple Digital Masters | Sound Check playback measured around -16 LUFS (third-party measurement, widely corroborated; Apple publishes no music loudness target) | <= -1 dBTP (published in the Apple Digital Masters brochure, with 24-bit native-rate sources and no clipping) | Community default for the -16 figure (tune freely): master Apple-first releases near -16 LUFS integrated and honor the published -1 dBTP ceiling | -1 dBTP/24-bit/no-clipping: Apple Digital Masters brochure; -16 LUFS: measured (Ian Shepherd 2022 + multi-source corroboration; Apple states -16 only for Podcasts) |
| Lossless delivery (WAV/FLAC master, archive) | free (match the mix, typically within the streaming push) | <= -1.5 dBTP | Community default (tune freely): -1.5 dBTP leaves codec-overshoot insurance for later transcoding | Community default; headroom rationale: iZotope codec-overshoot study |
| Club / loud EDM master | about -8..-6 LUFS | <= -1..-2 dBTP | Community default (tune freely): respected mastering references cluster -9..-5 by subgenre (techno colder, house/festival hotter); -6..-8 is the defensible center; if louder than -14 LUFS, keep <= -2 dBTP per the streaming row | Community default (references converge -6..-8); TP rule: Spotify, "Loudness normalization" article |
| Codec overshoot guidance | integrated loudness predicts overshoot better than true peak | 0.5-1.0 dB TP headroom is cheap insurance; quiet masters get boost-capped (about 1 dB) | Use to pick the ceiling for any delivery that will be transcoded | iZotope codec-overshoot study |

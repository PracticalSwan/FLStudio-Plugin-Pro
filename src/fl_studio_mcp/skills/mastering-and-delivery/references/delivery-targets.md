# Delivery targets

Declare the row before starting the mastering loop. Integrated loudness is
ITU-R BS.1770 gated (BS.1770-5, 2023 revision). True peak is dBTP. The
source column names the primary source for that row — numbers without a
primary source are labeled community default.

| Target | Integrated loudness | True peak | Notes | Source |
|---|---|---|---|---|
| Streaming (Spotify default preset) | -14 LUFS | <= -1 dBTP; <= -2 dBTP when pushed louder than -14 LUFS | Spotify normalizes playback to this level; pushing hotter buys no loudness, only lost dynamics | Spotify, "Loudness normalization" article (support.spotify.com) |
| Streaming listener presets | Loud -11 / Normal -14 / Quiet -19 LUFS | per row above | The listener picks the preset; the master only needs to sit at the delivery level | Spotify, "Loudness normalization" article (support.spotify.com) |
| Broadcast (EBU region) | -23 LUFS +/-0.5 LU (live +/-1 LU) | <= -1 dBTP | EBU mode metering per Tech 3341; the strictest published window in this table | EBU R 128 (loudness normalisation) |
| Measurement algorithm | n/a (gating: relative + absolute) | n/a | All rows measure with gated integrated loudness, LRA, and true peak | ITU-R BS.1770-5 (2023) |
| YouTube | no published LUFS target | none published | Secondary: deliver to the streaming row and label the choice secondary — YouTube normalizes internally without a published number | Absence of a published YouTube target; streaming row applied as default |
| Apple Music / Apple Digital Masters | not stated here | not stated here | Do not master for Apple from this table — verify current Apple Digital Masters requirements first | Unverified — deliberately no number |
| Lossless delivery (WAV/FLAC master, archive) | free (match the mix, typically within the streaming push) | <= -1.5 dBTP | Community default (tune freely): -1.5 dBTP leaves codec-overshoot insurance for later transcoding | Community default; headroom rationale: iZotope codec-overshoot study |
| Club / loud EDM master | about -8..-10 LUFS | <= -1..-2 dBTP | Community default (tune freely): if louder than -14 LUFS, keep <= -2 dBTP per the streaming row | Community default; TP rule: Spotify, "Loudness normalization" article |
| Codec overshoot guidance | integrated loudness predicts overshoot better than true peak | 0.5-1.0 dB TP headroom is cheap insurance; quiet masters get boost-capped (about 1 dB) | Use to pick the ceiling for any delivery that will be transcoded | iZotope codec-overshoot study |

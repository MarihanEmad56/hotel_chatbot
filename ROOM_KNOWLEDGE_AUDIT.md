# Room knowledge audit

Audit snapshot: 2026-11-26. Counts are for 87 active room rows in the connected PostgreSQL database. No room or rate rows were deleted or reset.

## Bilingual fields and source status

| Field | English populated | Arabic populated | Notes |
|---|---:|---:|---|
| Room name | 87/87 | 0/87 | English names are marked SAMPLE and are not confirmed against hotel catalogs. |
| Description | 87/87 | 0/87 | English descriptions are generated demo text, not verified hotel copy. |
| Comparison description | 0/87 | 0/87 | Not recorded. |
| Room size | 87/87 | N/A | All rows SAMPLE; not verified measurements. |
| Adult capacity | 87/87 | N/A | All rows SAMPLE; not verified capacity. |
| Child capacity | 87/87 | N/A | All rows SAMPLE; not verified capacity. |
| Bed configuration | 87/87 | N/A | All rows SAMPLE; not verified configuration. |
| View | 87/87 | N/A | All rows SAMPLE; not verified view. |
| Indoor amenities | 0/87 | N/A | Not recorded. |
| Outdoor amenities | 0/87 | N/A | Not recorded. |
| Pool access type/details | 0/87 | N/A | Not recorded; no private-pool vs swim-up claims are supported by these rows. |
| Distinguishing features | 0/87 | N/A | Not recorded. |

**Verified room records: 0/87.** Every active room row has `data_status=SAMPLE`; the current descriptions/specifications identify themselves as synthetic demo values. The data source field is present for 87/87, and identifies the sample seed. These sample values remain labeled SAMPLE.

The official [ALL Accor Club Privé page](https://all.accor.com/hotel/C153/index.en.shtml) lists Villa Privé and Premium Villa. Their names do not match any of the eight Club Privé room names stored in this database. I therefore did not copy official specifications onto unmatched sample rows. Official data for the stored room catalogs at all four requested properties still needs to be reconciled room by room.

## Active room counts

| Hotel | Rooms |
|---|---:|
| Club Privé by Rixos Sharm El Sheikh | 8 |
| Rixos Premium Seagate | 8 |
| Rixos Radamis Sharm El Sheikh | 17 |
| Rixos Sharm El Sheikh | 8 |

## Rate data

The database contains 492 active rate plans and 131,628 daily rates, all marked SAMPLE. All stored daily rates use EGP. The API filters complete date ranges and sums nightly records; missing nights produce no price. Outputs label sample totals as indicative and not official. No official price was confirmed in this audit.

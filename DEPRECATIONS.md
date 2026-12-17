# Deprecations

Tracks deprecated sources and configuration and their target removal version, so
compatibility shims do not silently accumulate. See the policy in
[`doc/versioning.md`](doc/versioning.md).

Rules in brief: a deprecation ships in a minor release and is kept for at least
two minor releases; removal is batched into the next major release and never
happens in the same release as the deprecation.

| Item | Kind | Deprecated in | Replacement | Target removal | Ref |
|---|---|---|---|---|---|
| `add_days_to` | sensor option | 3.0.0 | `daysTo` is always available; remove the option | next major | [#7705](https://github.com/mampfes/hacs_waste_collection_schedule/issues/7705) |
| `awb_mainz_bingen_de` | source | 2.28.0 | shared `muellmax_de` source (`service: Mzb`, `mm_frm_ort_sel`: the old `ort`); KAW moved the calendar to Müllmax; UI entries are migrated automatically ([#8395](https://github.com/mampfes/hacs_waste_collection_schedule/issues/8395)) | next major | [#8400](https://github.com/mampfes/hacs_waste_collection_schedule/issues/8400) |
| `byron_nsw_gov_au` | source | 3.0.0 | shared `recyclecoach_com` source (`project_id: 592`, `district_id: BYSC`) | next major | n/a |
| `east_ayrshire_gov_uk` | source | 3.0.0 | shared `recollect_net` source (area `EastAyrshireUK`, `service_id: waste`, `locale: en-GB`) | next major | n/a |
| `grafikai_svara_lt`: `waste_object_ids` | argument | 3.0.0 | `containers` (open-data container IDs); the old API IDs no longer exist, so the argument is ignored | next major | [#8066](https://github.com/mampfes/hacs_waste_collection_schedule/pull/8066) |
| `hygea_be` | source | 3.0.0 | shared `recycleapp_be` source (`postcode`, `street`, `house_number`); Hygea's relaunched site embeds the Recycle! calendar | next major | n/a |
| `kaw_mainz_bingen_de` | source | 3.0.0 | shared `muellmax_de` source (`service: Mzb`, `mm_frm_ort_sel`: the old `ort`); KAW moved the calendar to Müllmax and the old API answers 404; UI entries are migrated automatically ([#8395](https://github.com/mampfes/hacs_waste_collection_schedule/issues/8395)) | next major | [#8400](https://github.com/mampfes/hacs_waste_collection_schedule/issues/8400) |

When you deprecate something, add a row here, log a one-time runtime warning in
the source, add a `Deprecated` entry to `CHANGELOG.md`, and point the source's
doc at the replacement.

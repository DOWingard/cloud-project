# DataNiz Metadata & Sharing

Each house's metadata is read from its own database when the cache loads. Every message carries its board in `asset_uid`, and the board's `assetUid` in the metadata is how a reading gets matched to its house, so House B's readings still count as House B's when they come from the copy in Derek's database.

The sensor name is the key each reading is stored under in the message, and words in it (`moist`, `water`/`liter`, `ammeter`/`current`) tell us the kind. The device location limits Q1 to kitchen fridges, and the unit, `maxValue` and Leon's `conversion` note are used to put everything in the same units: moisture in %, water in L and current in A.

House B data was shared to House A's database at 12/4 at 11:14 AM, which is the split point used for query completeness. House A isn't shared into House B's database because the extra redundancy is not needed.

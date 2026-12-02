-- D15: the image comparison use case is dropped; news and swipe-game remain.
-- For a database created before D15. The foreign key from strokes stops this if any
-- image-comparison stroke exists: back those up and delete them first (docs/decisions.md D15).
DELETE FROM use_cases WHERE name = 'image-comparison';

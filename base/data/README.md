# MUCK data

These templates supply the generated instance's player-facing help, news,
welcome, message-of-the-day, and server-description text. Review them before
opening a new system.

[wordlist.txt](wordlist.txt) is the server's required 4096-entry compression
dictionary. It was generated with the existing `topwords` utility from the
bundled data/MUF texts and server C/header sources, then sorted using `LC_ALL=C`.
It contains no production database material. The legacy server needs it even
when loading an uncompressed seed.

The [seed generator](../seed_db.py) copies these text files into a fresh private
instance and writes its database and complete tuning defaults beside them.
Runtime databases, delta files, credentials, and logs must not be committed.
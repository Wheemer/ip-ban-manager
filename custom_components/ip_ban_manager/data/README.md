# ISO Region Registry

`iso3166.json` contains only assigned ISO 3166-1 alpha-2 and ISO 3166-2 codes,
extracted from the JSON data shipped by Debian's `iso-codes` 4.20.1 package.
Source: https://salsa.debian.org/iso-codes-team/iso-codes

The registry is bundled so service validation needs no network request or new
Python dependency. It is loaded once in an executor when first needed.

The source data is LGPL-2.1-or-later. See `LICENSE.iso-codes`.
Copyright 2001-2008 Alastair McKinstry, 2004-2016 Christian Perrier,
and 2005-2026 Dr. Tobias Quathamer. Only code identifiers are retained;
names and translations are omitted.

"""The receipts page: the last build of a resume, each line beside the fact it rests on.

`callback receipts <job>` serves one page from this computer. It shows the resume as it was
built, marks each line backed, look at this or refused, and sets the fact a line cites beside
it with the words and numbers the two share lit in both. A line can be reworded there, and the
new wording is checked at once by the same function the build calls.

Three things hold it together:

- **One checker.** A line's state comes from `core.checks.grounding.check_bullet`, run here in
  Python. The page's script draws what it is sent and decides nothing.
- **It writes nothing.** No file in the data home is created or changed. A new wording is
  offered to copy, and the draft changes only when the person builds it.
- **This machine only.** `core.receipts.server` says how.

`view` reads the build and judges a line; `page` writes the HTML; `server` serves it.
"""

from __future__ import annotations

from core.receipts.server import QUIET_SECONDS, Receipts, serve, start
from core.receipts.view import ReceiptsError

__all__ = ["QUIET_SECONDS", "Receipts", "ReceiptsError", "serve", "start"]

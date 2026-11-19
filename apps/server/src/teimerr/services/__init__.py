"""Logic that the API and the jobs share: plain values in, plain values out.

Services take an `AsyncSession` from `Database.user_session()` or
`system_session()` and leave the transaction to the caller. They raise their
own exceptions; `teimerr.web` turns those into responses (decision 0018).
"""

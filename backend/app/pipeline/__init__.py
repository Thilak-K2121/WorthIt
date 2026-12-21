"""
Smartphone discovery ETL pipeline.

    extract.py    Tavily search  -> raw_discovery_items (staging)
    transform.py  staged items   -> Gemini (batched, concurrent) -> validated specs
    load.py       validated specs -> products / variants / product_sources
    etl.py        runs E -> T -> L and records the ProductDiscoveryRun
"""

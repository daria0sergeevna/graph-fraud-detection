
import importlib
import unittest
from pathlib import Path


def main():
    root = Path(__file__).resolve().parent
    assert root.joinpath('unified_experiment.py').exists()
    suite = unittest.defaultTestLoader.discover(str(root / 'tests'))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():
        raise SystemExit(1)
    print(
        'Python smoke checks passed. '
        'For integration with Neo4j: python verify_stream.py'
    )


if __name__ == '__main__':
    main()

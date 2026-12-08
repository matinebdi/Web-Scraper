from typing import Final

from scrapelab.core.errors import DataLimitError
from scrapelab.core.limits import MAX_COLUMNS_PER_DATASET, MAX_DATASETS, MAX_ROWS_PER_DATASET
from scrapelab.core.models import Dataset, DatasetKind


class DatasetMerger:
    """Joins the datasets of every page into one dataset per name.

    Datasets are matched by name, and names keep the order in which they were first
    seen. When a later dataset of the same name has other columns, the merged dataset
    has every column in first-seen order and the cells a row did not have are empty.
    At most ``MAX_DATASETS`` names are kept. Reaching that limit is not an error: a
    dataset whose name is held already always receives its rows, and of the new names
    that no longer fit the later ones are left out, those of tables after those of every
    other kind, so a page full of tables never pushes out its links or records. ``add``
    returns what it left out, so the caller can say so. Each name holds at most
    ``MAX_ROWS_PER_DATASET`` rows and ``MAX_COLUMNS_PER_DATASET`` columns once united; a
    call to ``add`` that would pass one of these raises ``DataLimitError`` and changes
    nothing, so everything added before it can still be read.

    One name used for two kinds of content (a table called ``Links``, say) is a mistake of
    the extractors, not of the page: ``add`` raises ``ValueError`` for it, which is not a
    ``ScraperError``, so ``ScrapeService`` lets it escape as the programming error it is.

    Attributes:
        row_count: Rows across all datasets added so far.
    """

    def __init__(self) -> None:
        """Create a merger that holds nothing yet."""
        self._names: Final[list[str]] = []
        self._kinds: Final[dict[str, DatasetKind]] = {}
        self._columns: Final[dict[str, list[str]]] = {}
        self._rows: Final[dict[str, list[tuple[str, ...]]]] = {}
        self._row_count: int = 0

    @property
    def row_count(self) -> int:
        """Rows across all datasets added so far."""
        return self._row_count

    def add(self, datasets: tuple[Dataset, ...]) -> tuple[Dataset, ...]:
        """Append the rows of one page's datasets to those of earlier pages.

        Args:
            datasets: What the extractors found on one page, in any order; two of them
                may share a name.

        Returns:
            The datasets left out because their names are new and ``MAX_DATASETS``
            names are held: those of every other kind, then the tables, each in the
            given order. Empty when everything was added.

        Raises:
            DataLimitError: If a dataset that is kept would pass ``MAX_ROWS_PER_DATASET``
                rows or, its columns united with the earlier ones,
                ``MAX_COLUMNS_PER_DATASET`` columns; nothing is added then.
            ValueError: If a dataset has the name of an earlier one, or of another one in
                the same call, but another kind. The extractors keep their names apart, so
                this is a programming error, not a property of the page; nothing is added
                then.
        """
        fitting = self._fitting_names(datasets)
        kept = tuple(dataset for dataset in datasets if dataset.name in fitting)
        self._check_limits(kept)
        for dataset in kept:
            if dataset.name not in self._kinds:
                self._names.append(dataset.name)
                self._kinds[dataset.name] = dataset.kind
                self._columns[dataset.name] = list(dataset.columns)
                self._rows[dataset.name] = []
            self._append(dataset)
        left_out = [dataset for dataset in datasets if dataset.name not in fitting]
        tables = [dataset for dataset in left_out if dataset.kind is DatasetKind.TABLE]
        others = [dataset for dataset in left_out if dataset.kind is not DatasetKind.TABLE]
        return (*others, *tables)

    def merged(self) -> tuple[Dataset, ...]:
        """Everything added so far, one dataset per name, in first-seen order.

        Returns:
            The merged datasets; rows added before a column appeared get an empty cell
            in that column.
        """
        result: list[Dataset] = []
        for name in self._names:
            columns = tuple(self._columns[name])
            width = len(columns)
            rows = tuple(row + ("",) * (width - len(row)) for row in self._rows[name])
            result.append(Dataset(name, self._kinds[name], columns, rows))
        return tuple(result)

    def _fitting_names(self, datasets: tuple[Dataset, ...]) -> set[str]:
        """The names of one page that are held already or still fit under ``MAX_DATASETS``.

        New names are given the free places in the page's order, those of every kind but
        tables first, then those of tables.
        """
        fitting = set(self._kinds)
        room = MAX_DATASETS - len(self._names)
        ranked = [dataset for dataset in datasets if dataset.kind is not DatasetKind.TABLE]
        ranked.extend(dataset for dataset in datasets if dataset.kind is DatasetKind.TABLE)
        for dataset in ranked:
            if dataset.name not in fitting and room > 0:
                fitting.add(dataset.name)
                room -= 1
        return fitting

    def _check_limits(self, datasets: tuple[Dataset, ...]) -> None:
        """Refuse a page that would pass a limit or mix kinds, before anything changes.

        Raises:
            DataLimitError: If a name would pass ``MAX_ROWS_PER_DATASET`` rows or
                ``MAX_COLUMNS_PER_DATASET`` columns.
            ValueError: If a name would be used for two kinds of content.
        """
        rows_after: dict[str, int] = {}
        kinds: dict[str, DatasetKind] = dict(self._kinds)
        columns_after: dict[str, set[str]] = {}
        for dataset in datasets:
            earlier_columns = set(self._columns.get(dataset.name, ()))
            united = columns_after.setdefault(dataset.name, earlier_columns)
            united.update(dataset.columns)
            if len(united) > MAX_COLUMNS_PER_DATASET:
                message = f"dataset {dataset.name!r} would pass {MAX_COLUMNS_PER_DATASET} columns"
                raise DataLimitError(message)
            kind = kinds.setdefault(dataset.name, dataset.kind)
            if kind is not dataset.kind:
                message = f"dataset {dataset.name!r} is {kind.name}, got {dataset.kind.name}"
                raise ValueError(message)
            earlier = rows_after.get(dataset.name, len(self._rows.get(dataset.name, ())))
            rows_after[dataset.name] = earlier + len(dataset.rows)
            if rows_after[dataset.name] > MAX_ROWS_PER_DATASET:
                message = f"dataset {dataset.name!r} would pass {MAX_ROWS_PER_DATASET} rows"
                raise DataLimitError(message)

    def _append(self, dataset: Dataset) -> None:
        """Add new columns to the merged dataset, then its rows in the merged column order."""
        columns = self._columns[dataset.name]
        added = [column for column in dataset.columns if column not in columns]
        columns.extend(added)
        position = {column: index for index, column in enumerate(dataset.columns)}
        order = tuple(position.get(column) for column in columns)
        rows = self._rows[dataset.name]
        for row in dataset.rows:
            rows.append(tuple("" if index is None else row[index] for index in order))
        self._row_count += len(dataset.rows)

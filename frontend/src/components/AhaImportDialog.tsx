import { useState, type ReactNode } from "react";
import { Link } from "@tanstack/react-router";
import { ArrowRight, CircleCheck, EyeOff, FileUp, type LucideIcon } from "lucide-react";
import type { AhaColumn, AhaImportResult, AhaPreview } from "@/api/types";
import { ErrorAlert, FieldLabel, PermissionNote } from "@/components/solutions/shared";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useAhaImport, useAhaPreview } from "@/hooks/useAha";
import { useTiers } from "@/hooks/useCatalog";
import { can, useMe } from "@/hooks/useMe";
import { useSolutions } from "@/hooks/useSolutions";
import { errorMessage } from "@/lib/errors";
import { missingColumnsMessage } from "@/lib/imports";

// Each role is a word and an icon, never a colour alone.
const ROLE: Record<AhaColumn["role"], { label: string; icon: LucideIcon }> = {
  recognised: { label: "Recognised", icon: CircleCheck },
  passed_through: { label: "Passed through", icon: ArrowRight },
  ignored: { label: "Ignored", icon: EyeOff },
};

/** A preview that has a row to show: an empty file never gets as far as the second step. */
type Loaded = AhaPreview & { selected: NonNullable<AhaPreview["selected"]> };

// The preview's row index is 0-based; people count rows from 1, and an unlabelled row is "Row N".
const rowName = (label: string, index: number) => label || `Row ${index + 1}`;

function ColumnsTable({
  columns,
  isOn,
  onFlip,
}: {
  columns: AhaColumn[];
  isOn: (column: AhaColumn) => boolean;
  onFlip: (header: string) => void;
}) {
  return (
    <Table aria-label="Columns in this row">
      <TableHeader>
        <TableRow>
          <TableHead>Header</TableHead>
          <TableHead>How it is read</TableHead>
          <TableHead>Sample value</TableHead>
          <TableHead>Include column</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {columns.map((column) => {
          const { label, icon: Icon } = ROLE[column.role];
          return (
            <TableRow key={column.slug}>
              <TableCell className="max-w-48 font-medium whitespace-normal">
                {column.header}
              </TableCell>
              <TableCell>
                <Badge variant="outline">
                  <Icon aria-hidden />
                  {label}
                </Badge>
                {column.context_key && (
                  <span className="ml-2 font-mono text-xs text-muted-foreground">
                    {column.context_key}
                  </span>
                )}
              </TableCell>
              <TableCell className="max-w-xs whitespace-normal">
                <span className="line-clamp-2">{column.has_value ? column.sample : "(None)"}</span>
              </TableCell>
              <TableCell>
                <Switch
                  checked={isOn(column)}
                  disabled={!column.has_value}
                  onCheckedChange={() => onFlip(column.header)}
                  aria-label={`Include column ${column.header}`}
                />
              </TableCell>
            </TableRow>
          );
        })}
      </TableBody>
    </Table>
  );
}

/** The three steps: select a file, check how the row is read, read the summary. Closing the dialog unmounts it, so each visit starts clean. */
function ImportFlow({ solutionId, onClose }: { solutionId?: string; onClose: () => void }) {
  const upload = useAhaPreview();
  const importRow = useAhaImport();
  const solutions = useSolutions();
  const { tierLabel } = useTiers();
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<Loaded | null>(null);
  const [noRows, setNoRows] = useState(false);
  // Headers whose switch differs from its default: on, or off for an ignored column.
  const [flipped, setFlipped] = useState<ReadonlySet<string>>(new Set());
  const [target, setTarget] = useState<"new" | "existing">(solutionId ? "existing" : "new");
  const [chosen, setChosen] = useState(solutionId ?? "");
  const [done, setDone] = useState<{ result: AhaImportResult; label: string } | null>(null);

  /** The file is sent again for every sheet and row: the server keeps no state between previews. */
  const load = (next: File, sheet?: string, row?: number) => {
    setFile(next);
    setNoRows(false);
    importRow.reset(); // an earlier import's error is about the row that was showing
    upload.mutate(
      { file: next, sheet, row },
      {
        onSuccess: (data) => {
          if (data.selected) {
            setPreview({ ...data, selected: data.selected });
            setFlipped(new Set());
          } else {
            setNoRows(true);
          }
        },
      },
    );
  };
  const reload = (sheet?: string, row?: number) => file && load(file, sheet, row);
  const pick = (files?: FileList | null) => {
    const first = files?.[0];
    if (first) load(first);
  };

  // Before a first preview the file is the problem; after one, it is the sheet that was just selected.
  const problem = noRows
    ? `Could not ${preview ? "load sheet" : "read file"}. It has no rows to import.`
    : upload.isError
      ? (missingColumnsMessage(upload.error) ??
        errorMessage(upload.error, preview ? "load row" : "upload file"))
      : null;

  if (done) {
    const { result, label } = done;
    const nothingNew = result.added.length + result.changed.length === 0;
    return (
      <>
        <DialogHeader>
          <DialogTitle>Row imported</DialogTitle>
          <DialogDescription>
            Drafts are not started. Open the solution to continue.
          </DialogDescription>
        </DialogHeader>
        <p role="status" className="text-sm">
          {nothingNew
            ? "Nothing new in this row"
            : `Imported row '${label}': ${result.added.length} added, ${result.changed.length} changed, ${result.unchanged.length} unchanged`}
        </p>
        {result.created_solution && <p className="text-sm">Solution created</p>}
        <DialogFooter>
          <Button asChild>
            <Link
              to="/solutions/$solutionId"
              params={{ solutionId: result.solution_id }}
              onClick={onClose}
            >
              Open solution
            </Link>
          </Button>
        </DialogFooter>
      </>
    );
  }

  if (!preview) {
    return (
      <>
        <DialogHeader>
          <DialogTitle>Import from Aha!</DialogTitle>
          <DialogDescription>
            You check how each column is read before anything is added.
          </DialogDescription>
        </DialogHeader>
        <div
          onDragOver={(event) => event.preventDefault()}
          onDrop={(event) => {
            event.preventDefault();
            pick(event.dataTransfer.files);
          }}
          className="grid justify-items-center gap-2 rounded-lg border border-dashed p-6 text-center"
        >
          <FileUp aria-hidden className="size-6 text-muted-foreground" />
          <FieldLabel htmlFor="aha-file">
            Drag and drop or select an Aha! export (.csv, .xlsx)
          </FieldLabel>
          <Input
            id="aha-file"
            type="file"
            accept=".csv,.xlsx"
            disabled={upload.isPending}
            onChange={(event) => pick(event.target.files)}
          />
        </div>
        {upload.isPending && <p role="status">Uploading file...</p>}
        {problem && <ErrorAlert>{problem}</ErrorAlert>}
      </>
    );
  }

  const { selected } = preview;
  const sheet = preview.sheets.find((candidate) => candidate.name === selected.sheet);
  const isOn = (column: AhaColumn) =>
    column.has_value && (column.role !== "ignored") !== flipped.has(column.header);
  const included = selected.columns.filter(isOn).length;
  const busy = upload.isPending || importRow.isPending;

  const submit = () =>
    importRow.mutate(
      {
        blob_key: preview.blob_key,
        sheet: selected.sheet,
        row_index: selected.row,
        solution_id: target === "existing" ? chosen : null,
        // A column the user switched on that the importer would ignore, and one it would read that they switched off.
        include_ignored: selected.columns
          .filter((column) => column.role === "ignored" && isOn(column))
          .map((column) => column.header),
        exclude: selected.columns
          .filter((column) => column.role !== "ignored" && column.has_value && !isOn(column))
          .map((column) => column.header),
      },
      {
        onSuccess: (result) => setDone({ result, label: rowName(selected.label, selected.row) }),
      },
    );

  return (
    <>
      <DialogHeader>
        <DialogTitle>Review the row</DialogTitle>
        <DialogDescription>Importing does not set the tier or start any drafts.</DialogDescription>
      </DialogHeader>

      {preview.sheets.length > 1 && (
        <Tabs
          value={selected.sheet}
          onValueChange={(name) =>
            reload(
              name,
              preview.sheets.find((candidate) => candidate.name === name)?.rows[0]?.index,
            )
          }
        >
          <TabsList aria-label="Sheets">
            {preview.sheets.map((candidate) => (
              <TabsTrigger key={candidate.name} value={candidate.name} disabled={busy}>
                {candidate.name}
              </TabsTrigger>
            ))}
          </TabsList>
        </Tabs>
      )}

      <div className="flex flex-wrap items-end gap-3">
        <div className="min-w-0 flex-1 space-y-1">
          <FieldLabel htmlFor="aha-row">Select a row</FieldLabel>
          <Select
            id="aha-row"
            value={String(selected.row)}
            disabled={busy}
            onChange={(event) => reload(selected.sheet, Number(event.target.value))}
          >
            {sheet?.rows.map((row) => (
              <option key={row.index} value={row.index}>
                {row.label ? `${row.label} (row ${row.index + 1})` : rowName("", row.index)}
              </option>
            ))}
          </Select>
          {sheet && sheet.row_count > sheet.rows.length && (
            <p className="text-xs text-muted-foreground">
              Showing the first {sheet.rows.length} of {sheet.row_count} rows
            </p>
          )}
        </div>
        {selected.tier_hint && (
          <Badge variant="secondary">File says {tierLabel(selected.tier_hint)}</Badge>
        )}
      </div>
      {upload.isPending && <p role="status">Loading row...</p>}

      <ColumnsTable
        columns={selected.columns}
        isOn={isOn}
        onFlip={(header) =>
          setFlipped((current) => {
            const next = new Set(current);
            if (!next.delete(header)) next.add(header);
            return next;
          })
        }
      />

      <fieldset className="space-y-2">
        <legend className="text-sm font-medium">Import into</legend>
        {(
          [
            ["new", "Create solution"],
            ["existing", "Add to existing solution"],
          ] as const
        ).map(([value, label]) => (
          <label key={value} className="flex items-center gap-2 text-sm">
            <input
              type="radio"
              name="aha-target"
              className="size-4 accent-primary"
              checked={target === value}
              onChange={() => setTarget(value)}
            />
            {label}
          </label>
        ))}
        {target === "existing" && (
          <div className="space-y-1">
            <FieldLabel htmlFor="aha-solution">Select a solution</FieldLabel>
            <Select
              id="aha-solution"
              value={chosen}
              onChange={(event) => setChosen(event.target.value)}
            >
              <option value="">Select a solution</option>
              {solutions.data?.map((solution) => (
                <option key={solution.id} value={solution.id}>
                  {solution.name}
                </option>
              ))}
            </Select>
          </div>
        )}
      </fieldset>

      {importRow.isError && <ErrorAlert>{errorMessage(importRow.error, "import row")}</ErrorAlert>}
      {problem && <ErrorAlert>{problem}</ErrorAlert>}
      <DialogFooter>
        <DialogClose asChild>
          <Button variant="outline">Cancel</Button>
        </DialogClose>
        <Button
          disabled={busy || included === 0 || (target === "existing" && !chosen)}
          onClick={submit}
        >
          {importRow.isPending ? "Importing row..." : "Import row"}
        </Button>
      </DialogFooter>
    </>
  );
}

const NO_IMPORT_PERMISSION =
  "You can add context but not import from Aha!. Contact your administrator to get access.";

/**
 * The dialog behind every Import from Aha! button. Put it **above** the buttons that open it, at a position
 * that doesn't change: importing the first solution swaps a page's empty state for its list, and a dialog
 * that lived inside the empty state would vanish with it, before the summary could be read. Opened from a
 * solution (`solutionId`) it adds to that solution; otherwise it starts on a new one.
 */
export function AhaImportDialog({
  solutionId,
  children,
}: {
  solutionId?: string;
  /** The page, with an `AhaImportButton` somewhere inside it. */
  children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      {children}
      <DialogContent className="max-h-[calc(100%-2rem)] overflow-y-auto sm:max-w-3xl">
        <ImportFlow solutionId={solutionId} onClose={() => setOpen(false)} />
      </DialogContent>
    </Dialog>
  );
}

/**
 * Opens the surrounding `AhaImportDialog`; focus returns here when the dialog closes. Importing needs
 * `import:run` and `context:write`. The button is disabled without them and points at `describedBy` (the
 * page's note for a missing `context:write`) or at its own note.
 */
export function AhaImportButton({ describedBy }: { describedBy?: string }) {
  const { data: me } = useMe();
  const canWrite = can(me, "context:write");
  const canImport = can(me, "import:run");
  const disabled = !canWrite || !canImport;

  return (
    <>
      <DialogTrigger asChild>
        <Button
          variant="outline"
          disabled={disabled}
          aria-describedby={
            disabled ? (canWrite ? "aha-import-permission" : describedBy) : undefined
          }
        >
          <FileUp aria-hidden />
          Import from Aha!
        </Button>
      </DialogTrigger>
      {canWrite && !canImport && (
        <PermissionNote id="aha-import-permission">{NO_IMPORT_PERMISSION}</PermissionNote>
      )}
    </>
  );
}

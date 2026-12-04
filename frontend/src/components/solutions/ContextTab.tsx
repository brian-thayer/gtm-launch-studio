import { useRef, useState, type FormEvent } from "react";
import { FileText, Trash2 } from "lucide-react";
import type { Fact, Source } from "@/api/types";
import { AhaImportButton, AhaImportDialog } from "@/components/AhaImportDialog";
import { BrandIcon, EmptyState } from "@/components/brand";
import {
  ErrorAlert,
  FieldLabel,
  NO_WRITE_PERMISSION,
  PermissionNote,
} from "@/components/solutions/shared";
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
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Textarea } from "@/components/ui/textarea";
import { can, useMe } from "@/hooks/useMe";
import { useAddDocument, useAddNote, useFacts, useRemoveSource } from "@/hooks/useSolutions";
import { errorMessage } from "@/lib/errors";

// The kind as a badge, and as a word inside a sentence ("Remove document?"): sentence case, so "Aha!" keeps its capital.
const KIND_LABEL: Record<Source["kind"], string> = {
  note: "Note",
  document: "Document",
  aha_file: "Aha! file",
  profile: "Catalog",
};
const KIND_WORD: Record<Source["kind"], string> = {
  note: "note",
  document: "document",
  aha_file: "Aha! file",
  profile: "competitor profile",
};
const kindWord = (kind: Source["kind"]) => KIND_WORD[kind];

// A hint for the file picker only: the server checks the type and the content of every upload.
const ACCEPT = ".md,.txt,.docx,.pdf";

/** The facts in the order the backend sent them (by source, then keypath), one group per source. */
function groupBySource(facts: Fact[]): { source: Source; facts: Fact[] }[] {
  const groups = new Map<string, { source: Source; facts: Fact[] }>();
  for (const fact of facts) {
    const group = groups.get(fact.source.id) ?? { source: fact.source, facts: [] };
    group.facts.push(fact);
    groups.set(fact.source.id, group);
  }
  return [...groups.values()];
}

function AddNoteForm({ solutionId, disabled }: { solutionId: string; disabled: boolean }) {
  const addNote = useAddNote(solutionId);
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");

  const submit = (event: FormEvent) => {
    event.preventDefault();
    addNote.mutate(
      { text, title: title.trim() },
      {
        onSuccess: () => {
          setTitle("");
          setText("");
        },
      },
    );
  };

  return (
    <form onSubmit={submit} className="space-y-3" aria-labelledby="add-note-heading">
      <h3 id="add-note-heading" className="text-base font-medium">
        Add note
      </h3>
      <div className="space-y-1">
        <FieldLabel htmlFor="note-title">Title</FieldLabel>
        <Input
          id="note-title"
          value={title}
          onChange={(event) => setTitle(event.target.value)}
          disabled={disabled}
          aria-describedby={disabled ? "context-permission" : undefined}
        />
      </div>
      <div className="space-y-1">
        <FieldLabel htmlFor="note-text" required>
          Note
        </FieldLabel>
        <Textarea
          id="note-text"
          value={text}
          onChange={(event) => setText(event.target.value)}
          required
          disabled={disabled}
          aria-describedby={disabled ? "context-permission" : undefined}
        />
      </div>
      <Button type="submit" disabled={disabled || addNote.isPending || !text.trim()}>
        {addNote.isPending ? "Adding note..." : "Add note"}
      </Button>
      {addNote.isError && <ErrorAlert>{errorMessage(addNote.error, "add note")}</ErrorAlert>}
      {addNote.isSuccess && (
        <p role="status" className="text-sm">
          Note added
        </p>
      )}
    </form>
  );
}

function UploadDocumentForm({ solutionId, disabled }: { solutionId: string; disabled: boolean }) {
  const addDocument = useAddDocument(solutionId);
  const [file, setFile] = useState<File | null>(null);
  // Changing the key empties the file input once a file is in, which React can't do through `value`.
  const [inputKey, setInputKey] = useState(0);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!file) return;
    addDocument.mutate(file, {
      onSuccess: () => {
        setFile(null);
        setInputKey((key) => key + 1);
      },
    });
  };

  return (
    <form onSubmit={submit} className="space-y-3" aria-labelledby="upload-document-heading">
      <h3 id="upload-document-heading" className="text-base font-medium">
        Upload document
      </h3>
      <div className="space-y-1">
        <FieldLabel htmlFor="document-file">Select a document</FieldLabel>
        <Input
          key={inputKey}
          id="document-file"
          type="file"
          accept={ACCEPT}
          disabled={disabled}
          onChange={(event) => setFile(event.target.files?.[0] ?? null)}
          aria-describedby={disabled ? "context-permission" : "document-help"}
        />
        <p id="document-help" className="text-xs text-muted-foreground">
          Markdown, text, Word and PDF files. Each heading becomes a fact the drafts can cite.
        </p>
      </div>
      <Button type="submit" disabled={disabled || addDocument.isPending || !file}>
        {addDocument.isPending ? "Uploading file..." : "Upload document"}
      </Button>
      {addDocument.isError && (
        <ErrorAlert>{errorMessage(addDocument.error, "upload file")}</ErrorAlert>
      )}
      {addDocument.isSuccess && (
        <p role="status" className="text-sm">
          {addDocument.data.already_present
            ? "This document is already in the solution"
            : "Document added"}
        </p>
      )}
    </form>
  );
}

function RemoveSourceDialog({
  solutionId,
  source,
  onClose,
  onRemoved,
  onCloseAutoFocus,
}: {
  solutionId: string;
  source: Source | null;
  onClose: () => void;
  onRemoved: (source: Source) => void;
  onCloseAutoFocus: (event: Event) => void;
}) {
  const remove = useRemoveSource(solutionId);
  const word = source ? kindWord(source.kind) : "source";

  return (
    <Dialog
      open={source !== null}
      onOpenChange={(open) => {
        if (!open) {
          remove.reset();
          onClose();
        }
      }}
    >
      <DialogContent onCloseAutoFocus={onCloseAutoFocus}>
        <DialogHeader>
          <DialogTitle>Remove {word}?</DialogTitle>
          <DialogDescription>
            Its facts leave the solution's context. Drafts already written keep their citations.
          </DialogDescription>
        </DialogHeader>
        {remove.isError && <ErrorAlert>{errorMessage(remove.error, `remove ${word}`)}</ErrorAlert>}
        <DialogFooter>
          <DialogClose asChild>
            <Button variant="outline">Cancel</Button>
          </DialogClose>
          <Button
            variant="destructive"
            disabled={remove.isPending}
            onClick={() =>
              source && remove.mutate(source.id, { onSuccess: () => onRemoved(source) })
            }
          >
            {remove.isPending ? `Removing ${word}...` : `Remove ${word}`}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** What the drafts can cite: notes and documents added to the solution, as facts grouped by source. */
export function ContextTab({ solutionId }: { solutionId: string }) {
  const { data: me } = useMe();
  const facts = useFacts(solutionId);
  const [removing, setRemoving] = useState<Source | null>(null);
  // Said after a source is removed, because its row is gone and the dialog is closed.
  const [removed, setRemoved] = useState<string | null>(null);
  const opener = useRef<HTMLElement | null>(null);
  const canWrite = can(me, "context:write");

  // Radix returns focus to the dialog's own trigger, and this one dialog (shared by every row) has none.
  // Focus goes back to the button that opened it, or to the Facts heading when that row is gone.
  const restoreFocus = (event: Event) => {
    event.preventDefault();
    (opener.current?.isConnected
      ? opener.current
      : document.getElementById("facts-heading")
    )?.focus();
  };

  return (
    <div className="space-y-8">
      {!canWrite && <PermissionNote id="context-permission">{NO_WRITE_PERMISSION}</PermissionNote>}
      <div className="grid gap-8 md:grid-cols-2 xl:grid-cols-3">
        <AddNoteForm solutionId={solutionId} disabled={!canWrite} />
        <UploadDocumentForm solutionId={solutionId} disabled={!canWrite} />
        <section aria-labelledby="import-aha-heading" className="space-y-3">
          <h3 id="import-aha-heading" className="text-base font-medium">
            Import from Aha!
          </h3>
          <p className="text-sm text-muted-foreground">
            Read one row of an Aha! export. Each value becomes a fact the drafts can cite.
          </p>
          <AhaImportDialog solutionId={solutionId}>
            <AhaImportButton describedBy="context-permission" />
          </AhaImportDialog>
        </section>
      </div>

      <section aria-labelledby="facts-heading" className="space-y-4">
        <h2 id="facts-heading" tabIndex={-1} className="text-xl outline-none">
          Facts
        </h2>
        <p role="status" className="text-sm">
          {removed}
        </p>
        {facts.isPending && <p role="status">Loading facts...</p>}
        {facts.isError && <ErrorAlert>{errorMessage(facts.error, "load facts")}</ErrorAlert>}
        {facts.data?.length === 0 && (
          <EmptyState
            icon={<BrandIcon slot="notes" fallback={FileText} />}
            title="No context yet"
            description="Add a note or upload a document. Each one becomes facts that the drafts can cite."
          />
        )}
        {facts.data &&
          groupBySource(facts.data).map(({ source, facts: sourceFacts }) => (
            <div key={source.id} className="space-y-2">
              <div className="flex items-center gap-2">
                <h3 className="text-base font-medium">{source.label}</h3>
                <Badge variant="outline">{KIND_LABEL[source.kind]}</Badge>
                {source.kind === "profile" ? (
                  // Shared by every solution and kept in the catalog: nobody removes it from one solution.
                  <span className="ml-auto text-sm text-muted-foreground">
                    Shared by all solutions. Edit it in the catalog.
                  </span>
                ) : (
                  <Button
                    variant="ghost"
                    size="icon-sm"
                    className="ml-auto"
                    disabled={!canWrite}
                    aria-label={`Remove ${kindWord(source.kind)} ${source.label}`}
                    aria-describedby={canWrite ? undefined : "context-permission"}
                    onClick={(event) => {
                      opener.current = event.currentTarget;
                      setRemoved(null);
                      setRemoving(source);
                    }}
                  >
                    <Trash2 aria-hidden />
                  </Button>
                )}
              </div>
              <Table aria-label={`Facts from ${source.label}`}>
                <TableHeader>
                  <TableRow>
                    <TableHead>Label</TableHead>
                    <TableHead>Value</TableHead>
                    <TableHead>Fact ID</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {sourceFacts.map((fact) => (
                    <TableRow key={fact.id}>
                      <TableCell className="align-top">{fact.label}</TableCell>
                      <TableCell className="max-w-md align-top whitespace-normal">
                        <span className="line-clamp-2">{fact.value}</span>
                      </TableCell>
                      {/* A long ID wraps instead of squeezing the value out of the table. */}
                      <TableCell className="max-w-64 align-top font-mono text-xs break-all whitespace-normal">
                        {fact.id}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          ))}
      </section>

      <RemoveSourceDialog
        solutionId={solutionId}
        source={removing}
        onClose={() => setRemoving(null)}
        onRemoved={(source) => {
          setRemoved(`${KIND_LABEL[source.kind]} removed`);
          setRemoving(null);
        }}
        onCloseAutoFocus={restoreFocus}
      />
    </div>
  );
}

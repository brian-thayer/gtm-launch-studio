import { useRef, useState, type ReactNode } from "react";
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
import { useLlmStatus } from "@/hooks/useLlmStatus";
import { askText, asksFirst } from "@/lib/llm";

/** What is asked: the question, the confirming button, how many calls it makes, and what to do on yes. */
export interface ModelCallRequest {
  title: string;
  confirmLabel: string;
  /** How many model calls the action makes (the API's count), or null when it isn't known. */
  calls: number | null;
  run: () => void;
}

/**
 * Asks before an action that would call a real model (S46e). `ask(request)` runs it at once in mock mode, when
 * no worker runs (the drafts only wait) and when it would make no call; with a real or disagreeing worker, or
 * when the mode is not known (still loading, or could not be read: treated as real), it opens a dialog that
 * names the number of calls and says they cost money, and runs only on "confirm". Render
 * `dialog` once next to the buttons. The dialog has no trigger, so it gives focus back to the button itself.
 */
export function useConfirmModelCalls(): {
  ask: (request: ModelCallRequest) => void;
  dialog: ReactNode;
} {
  const status = useLlmStatus();
  const [request, setRequest] = useState<ModelCallRequest | null>(null);
  const opener = useRef<HTMLElement | null>(null);

  const ask = (next: ModelCallRequest) => {
    if (!asksFirst(status.data) || next.calls === 0) {
      next.run();
      return;
    }
    opener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setRequest(next);
  };

  const dialog = request ? (
    <Dialog open onOpenChange={(open) => !open && setRequest(null)}>
      <DialogContent
        onCloseAutoFocus={(event) => {
          event.preventDefault();
          opener.current?.focus();
        }}
      >
        <DialogHeader>
          <DialogTitle>{request.title}</DialogTitle>
          <DialogDescription>{askText(status.data, request.calls)}</DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <DialogClose asChild>
            <Button variant="outline">Cancel</Button>
          </DialogClose>
          <Button
            onClick={() => {
              const confirmed = request;
              setRequest(null);
              confirmed.run();
            }}
          >
            {request.confirmLabel}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  ) : null;

  return { ask, dialog };
}

"use client";

import { useEffect, useReducer, useRef } from "react";
import { api, ApiError } from "@/lib/api";
import { askReducer, CUT_OFF, initialAskState } from "@/lib/ask/ask-state";

/** Asks a question and follows its stream. A new question cancels the one before (its events are dropped). */
export function useAsk() {
  const [state, dispatch] = useReducer(askReducer, initialAskState);
  const running = useRef<AbortController | null>(null);

  /** `previous`: up to 3 earlier questions of this screen, oldest first, for follow-ups (D60) */
  const ask = async (question: string, asOf: string | null, previous: string[] = []) => {
    running.current?.abort();
    const controller = new AbortController();
    running.current = controller;
    dispatch({ type: "start", question, asOf, previous });
    let finished = false;
    try {
      const input = { question, as_of: asOf, ...(previous.length > 0 ? { previous_questions: previous } : {}) };
      for await (const event of api.ask.ask(input, controller.signal)) {
        if (controller.signal.aborted) return;
        dispatch({ type: "event", event });
        if (event.type === "done") finished = true;
      }
      if (!finished && !controller.signal.aborted) dispatch({ type: "failed", error: CUT_OFF, now: Date.now() });
    } catch (error) {
      if (controller.signal.aborted) return; // replaced by a newer question, or the page closed
      const failure = error instanceof ApiError ? error : CUT_OFF;
      dispatch({ type: "failed", error: failure, now: Date.now() });
    }
  };

  // Blocked (429): count down once a second; the API decides again on the next question
  const blocked = state.blockedSeconds > 0;
  useEffect(() => {
    if (!blocked) return;
    const timer = setInterval(() => dispatch({ type: "tick", now: Date.now() }), 1000);
    return () => clearInterval(timer);
  }, [blocked]);

  // Leaving the page closes the stream
  useEffect(() => () => running.current?.abort(), []);

  return { state, ask, blocked };
}

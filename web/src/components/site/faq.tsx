import { ChevronDown } from "lucide-react";

// One list for the page and for search engines (FAQPage structured data), so the two never disagree.
export const FAQ = [
  {
    question: "What can I upload?",
    answer:
      "PDF, Word (.docx) and saved web pages (.html), up to 20 MB each. Scanned PDFs that contain only images of text can't be read yet.",
  },
  {
    question: "Does ClaimWise answer in its own words?",
    answer:
      "Not yet. Today it shows the clauses that match your question, from your documents and the shared library. Written answers that cite those clauses are coming.",
  },
  {
    question: "Can I ask in Hindi?",
    answer:
      "Yes. Ask in English, Hindi or Hinglish. ClaimWise also searches an English version of your question, and shows each clause in the document's own words.",
  },
  {
    question: "Who can see my documents?",
    answer:
      "Only you. The shared library holds public documents, such as IRDAI regulations and circulars, added by the ClaimWise team.",
  },
  {
    question: "What if my policy wording changes?",
    answer:
      "Upload the new wording as a new version of the same document, with the date it starts. The old version stays, and ClaimWise uses the one that was in force on the date you ask about.",
  },
  {
    question: "Is this legal or financial advice?",
    answer:
      "No. ClaimWise shows what your documents say. For a decision about a claim, talk to your insurer or a licensed adviser.",
  },
];

export function Faq() {
  return (
    <div className="faq">
      {FAQ.map((item) => (
        <details key={item.question}>
          <summary>
            {item.question}
            <ChevronDown className="icon size-5" aria-hidden="true" />
          </summary>
          <p>{item.answer}</p>
        </details>
      ))}
    </div>
  );
}

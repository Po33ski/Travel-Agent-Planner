import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";

// The concierge writes Markdown. Raw HTML in it is skipped, react-markdown drops unsafe URLs (javascript:),
// links open in a new tab without the referrer, and images are not loaded (no tracking pixels from a reply).
const components: Components = {
  a: ({ href, children }) => (
    <a href={href} target="_blank" rel="noopener noreferrer">
      {children}
    </a>
  ),
  table: ({ children }) => (
    <div className="table-scroll">
      <table>{children}</table>
    </div>
  ),
  img: ({ alt }) => (alt ? <span>{alt}</span> : null),
};

const remarkPlugins = [remarkGfm];

export default function Markdown({ text }: { text: string }) {
  return (
    <ReactMarkdown remarkPlugins={remarkPlugins} components={components} skipHtml>
      {text}
    </ReactMarkdown>
  );
}

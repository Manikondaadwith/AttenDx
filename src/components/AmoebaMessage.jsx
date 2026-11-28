import { memo } from "react";
import Markdown, { defaultUrlTransform } from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import "katex/dist/katex.min.css";

function linkUrl(url) {
  return /^(?:https?:\/\/|\/(?!\/)|#)/i.test(url) ? defaultUrlTransform(url) : "";
}

const components = {
  img: ({alt}) => alt || "",
  table: ({children}) => <div className="amoeba-table-scroll" tabIndex={0}><table>{children}</table></div>,
  a: ({href, children}) => href ? <a href={href} target="_blank" rel="noopener noreferrer">{children}</a> : children,
};

export default memo(function AmoebaMessage({ children }) {
  return <div className="amoeba-markdown"><Markdown skipHtml urlTransform={linkUrl} components={components}
    remarkPlugins={[remarkGfm, remarkMath]} rehypePlugins={[[rehypeKatex,{trust:false}]]}>{children}</Markdown></div>;
});

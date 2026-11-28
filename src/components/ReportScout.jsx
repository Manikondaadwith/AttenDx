import { useMemo } from "react";
import AIAssistant from "./AIAssistant.jsx";
import { reportTopics } from "./scoutGuide.js";

export default function ReportScout({item}) {
  const topics = useMemo(() => reportTopics(item), [item]);
  return <AIAssistant key={item.report_id || item.id} page="Analysis" reportKey={item.report_id || item.id}
    topics={topics} openOnMount />;
}

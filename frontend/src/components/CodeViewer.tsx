import Editor from '@monaco-editor/react';

const LANG_MAP: Record<string, string> = {
  python: 'python',
  javascript: 'javascript',
  typescript: 'typescript',
  tsx: 'typescript',
  java: 'java',
  cpp: 'cpp',
  c: 'c',
  csharp: 'csharp',
  go: 'go',
  rust: 'rust',
  sql: 'sql',
  html: 'html',
  css: 'css',
  scss: 'scss',
  json: 'json',
  yaml: 'yaml',
  xml: 'xml',
  markdown: 'markdown',
  bash: 'shell',
  dockerfile: 'dockerfile',
};

export function CodeViewer({
  code,
  language,
  height = '100%',
}: {
  code: string;
  language: string;
  height?: string | number;
}) {
  const monacoLang = LANG_MAP[language] || 'plaintext';
  return (
    <Editor
      height={height}
      language={monacoLang}
      value={code}
      theme="vs-dark"
      options={{
        readOnly: true,
        minimap: { enabled: false },
        fontSize: 12.5,
        fontFamily: "'JetBrains Mono', monospace",
        lineNumbers: 'on',
        scrollBeyondLastLine: false,
        wordWrap: 'off',
        automaticLayout: true,
        renderLineHighlight: 'line',
        padding: { top: 10, bottom: 10 },
      }}
    />
  );
}

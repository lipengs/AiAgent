(function () {
  if (typeof mermaid === 'undefined') return;
  mermaid.initialize({
    startOnLoad: true,
    theme: 'base',
    securityLevel: 'loose',
    fontFamily: "'WorkSans','Microsoft YaHei','PingFang SC',sans-serif",
    themeVariables: {
      background: '#FFFFFF',
      primaryColor: '#E7EFEA',
      primaryTextColor: '#16201D',
      primaryBorderColor: '#0D5C4E',
      secondaryColor: '#F7EEE2',
      secondaryBorderColor: '#A9702C',
      tertiaryColor: '#F5F6F3',
      lineColor: '#64716C',
      textColor: '#16201D',
      fontSize: '13px'
    },
    flowchart: {
      curve: 'basis',
      nodeSpacing: 34,
      rankSpacing: 46,
      padding: 12,
      useMaxWidth: true
    }
  });
})();

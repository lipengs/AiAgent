(function () {
  if (typeof mermaid === "undefined") return;
  var style = getComputedStyle(document.documentElement);
  var accent = style.getPropertyValue("--accent").trim() || "#2b5ce6";
  var accent2 = style.getPropertyValue("--accent2").trim() || "#0d9488";
  var ink = style.getPropertyValue("--ink").trim() || "#171a21";
  var muted = style.getPropertyValue("--muted").trim() || "#5c6677";
  var rule = style.getPropertyValue("--rule").trim() || "#e2e6ee";
  var bg2 = style.getPropertyValue("--bg2").trim() || "#ffffff";
  var font = "'Inter','Noto Sans SC','Microsoft YaHei',sans-serif";

  mermaid.initialize({
    startOnLoad: true,
    securityLevel: "loose",
    theme: "base",
    fontFamily: font,
    themeVariables: {
      fontFamily: font,
      fontSize: "14px",
      primaryColor: "#eef3ff",
      primaryTextColor: ink,
      primaryBorderColor: accent,
      secondaryColor: "#e6f6f3",
      secondaryTextColor: ink,
      secondaryBorderColor: accent2,
      tertiaryColor: bg2,
      tertiaryTextColor: ink,
      tertiaryBorderColor: rule,
      lineColor: "#7c8aa5",
      textColor: ink,
      edgeLabelBackground: bg2,
      clusterBkg: "#fbfcfe",
      clusterBorder: rule,
      titleColor: ink
    },
    flowchart: {
      curve: "basis",
      htmlLabels: true,
      nodeSpacing: 34,
      rankSpacing: 46,
      padding: 10
    }
  });
})();

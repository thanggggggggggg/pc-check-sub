// Adds a button to each command that copies its text. Without this script, the user selects the text.
for (const box of document.querySelectorAll(".command")) {
  const button = document.createElement("button");
  const text = box.querySelector(".num");
  button.type = "button";
  button.textContent = "Copy";
  button.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(text.textContent);
      button.textContent = "Copied";
    } catch {
      getSelection().selectAllChildren(text);
      button.textContent = "Press Ctrl+C";
    }
    setTimeout(() => { button.textContent = "Copy"; }, 2000);
  });
  box.append(button);
}

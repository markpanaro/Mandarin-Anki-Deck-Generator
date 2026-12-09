const cardCount = document.querySelector("[data-card-count]");
const downloadButton = document.querySelector("[data-download-button]");
const form = downloadButton?.closest("form");

function updateCardCount() {
    const rows = document.querySelectorAll("[data-card-row]");
    const count = rows.length;

    if (cardCount) {
        cardCount.textContent = `${count} ${count === 1 ? "card" : "cards"}`;
    }

    if (downloadButton) {
        downloadButton.disabled = count === 0;
    }
}

function getDownloadFilename(response) {
    const disposition = response.headers.get("Content-Disposition");

    if (!disposition) {
        return "mandarin-deck.apkg";
    }

    const match = disposition.match(/filename="?([^"]+)"?/);

    return match ? match[1] : "mandarin-deck.apkg";
}

document.querySelectorAll(".remove-card").forEach((button) => {
    button.addEventListener("click", () => {
        button.closest("[data-card-row]").remove();
        updateCardCount();
    });
});

if (form && downloadButton) {
    form.addEventListener("submit", async (event) => {
        if (event.submitter !== downloadButton) {
            return;
        }

        event.preventDefault();

        const originalText = downloadButton.textContent;
        const formData = new FormData(form);

        downloadButton.disabled = true;
        downloadButton.textContent = "Creating deck...";

        try {
            const response = await fetch(downloadButton.formAction, {
                method: "POST",
                body: formData,
            });

            if (!response.ok) {
                throw new Error("Deck generation failed.");
            }

            const blob = await response.blob();
            const filename = getDownloadFilename(response);

            const url = URL.createObjectURL(blob);
            const link = document.createElement("a");

            link.href = url;
            link.download = filename;

            document.body.appendChild(link);
            link.click();
            link.remove();

            URL.revokeObjectURL(url);
        } catch (error) {
            console.error(error);
            alert("Could not generate the deck. Please try again.");
        } finally {
            downloadButton.textContent = originalText;
            updateCardCount();
        }
    });
}

updateCardCount();

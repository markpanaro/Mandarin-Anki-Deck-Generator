const cardCount = document.querySelector("[data-card-count]");
const downloadButton = document.querySelector("[data-download-button]");
const prepareButton = document.querySelector("[data-prepare-button]");
const form = downloadButton?.closest("form");

const DOWNLOAD_ERROR_MESSAGE = "Could not generate the deck. Please try again.";

async function getErrorMessage(response) {
    try {
        const text = (await response.text()).trim();

        // Only show short plain text, never a full HTML error page.
        if (text && text.length <= 300 && !text.startsWith("<")) {
            return text;
        }
    } catch (error) {
        // Fall through to the generic message below.
    }

    return DOWNLOAD_ERROR_MESSAGE;
}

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
                alert(await getErrorMessage(response));
                return;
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
            alert(DOWNLOAD_ERROR_MESSAGE);
        } finally {
            downloadButton.textContent = originalText;
            updateCardCount();
        }
    });
}

if (prepareButton) {
    const prepareText = prepareButton.textContent;

    prepareButton.closest("form").addEventListener("submit", (event) => {
        if (event.submitter !== prepareButton) {
            return;
        }

        prepareButton.disabled = true;
        prepareButton.textContent = "Preparing...";
    });

    // Coming back with the browser's Back button can restore a stuck button.
    window.addEventListener("pageshow", (event) => {
        if (event.persisted) {
            prepareButton.disabled = false;
            prepareButton.textContent = prepareText;
        }
    });
}

// Refreshing after "Prepare cards" would send the form again and use Lara again.
// Replacing the history entry makes a refresh load a fresh page instead.
if (window.history.replaceState) {
    window.history.replaceState(null, "", window.location.href);
}

updateCardCount();

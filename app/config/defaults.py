"""Static defaults: taxonomy, exclusions, naming word lists. PRD sections 10.1, 10.7, 10.10, 15."""

# PRD 10.1 - folders excluded from scan by default.
DEFAULT_EXCLUDED_DIRS = {
    ".git", "node_modules", "venv", ".venv", "__pycache__",
    "AppData", "Windows", "Program Files", "Program Files (x86)",
    "System Volume Information", "$Recycle.Bin", ".idea", ".vscode",
}

# PRD 10.10 - standard folder taxonomy. category -> list of subcategories.
DEFAULT_TAXONOMY = {
    "Academic": ["Assignments", "Certificates", "Courses", "Research", "References"],
    "Finance": ["Bank Statements", "Bills", "Invoices", "Receipts", "Taxes"],
    "Personal": ["Career", "Housing", "Identity", "Legal", "Travel"],
    "Work": ["Applications", "Clients", "Contracts", "Projects", "Proposals",
             "Reports", "Technical References"],
    "Media": ["Photos", "Screenshots", "Videos", "Audio"],
    "Archives": [],
    "Software": [],
    "Uncategorized": [],
}

TOP_CATEGORIES = list(DEFAULT_TAXONOMY.keys())

# One-line meaning per category. Small local models pick the right branch far more
# often when the tree is annotated instead of being a bare list of names.
CATEGORY_HINTS = {
    "Academic": "study material: assignments, courses, research papers, certificates",
    "Finance": "anything about money: invoices, receipts, bills, bank statements, taxes, "
               "tickets you paid for",
    "Personal": "about the person: CV/resume, identity documents, legal, housing, travel",
    "Work": "professional output: client contracts, proposals, reports, project files",
    "Media": "photos, screenshots, video, audio",
    "Archives": "zip/rar/7z bundles and backups",
    "Software": "installers, apps, source code packages",
    "Uncategorized": "use only when the content is genuinely unclear",
}

# PRD 10.7 - words to drop from names when not meaningful.
NOISE_WORDS = {
    "final", "new", "copy", "latest", "fix", "fix2", "edited",
    "document", "untitled", "scan", "download", "downloaded", "draft2",
    "v1", "v2", "v3", "version",
}

# PRD 10.7 - words that may carry meaning, keep them.
IMPORTANT_WORDS = {
    "draft", "signed", "approved", "rejected", "archived", "confidential",
    "invoice", "contract", "receipt", "certificate",
}

# PRD 15 - reserved Windows device names. A stem equal to one of these is illegal.
RESERVED_WINDOWS_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}

ILLEGAL_NAME_CHARS = '<>:"/\\|?*'
MAX_NAME_LENGTH = 80          # PRD 10.7 rule 11
MAX_PATH_LENGTH = 255         # conservative per-component / practical cap

# Supported extensions (PRD 9.1 MVP).
DOC_EXTS = {".pdf", ".docx", ".txt", ".md"}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
ARCHIVE_EXTS = {".zip", ".rar", ".7z"}
STRUCTURED_EXTS = {".csv", ".json"}
SUPPORTED_EXTS = DOC_EXTS | IMAGE_EXTS | ARCHIVE_EXTS | STRUCTURED_EXTS

# PRD 10.16 - confidence thresholds.
AUTO_READY = 0.92
NEEDS_REVIEW = 0.70

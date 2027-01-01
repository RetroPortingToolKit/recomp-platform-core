package org.retroporting.platform;

import android.content.Intent;
import android.database.Cursor;
import android.net.Uri;
import android.provider.OpenableColumns;
import android.widget.Toast;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.Locale;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.atomic.AtomicReference;
import java.io.File;
import java.util.ArrayList;
import java.util.HashSet;
import org.libsdl.app.SDLActivity;

public abstract class DocumentActivity extends SDLActivity {
    // JNI uses null for cancellation and an empty path for fallback.
    private static final byte[] UNAVAILABLE = new byte[0];
    private volatile boolean destroyed;
    private static final int OPEN_DOCUMENT = 7319;
    private final AtomicReference<DocumentRequest> document = new AtomicReference<>();

    private static final class DocumentRequest {
        final String[] patterns;
        final CompletableFuture<byte[]> result = new CompletableFuture<>();

        DocumentRequest(String[] patterns) {
            this.patterns = patterns;
        }
    }

    /** Called on SDL's native thread. Android owns the document UI and reports
     * the result to the main thread, so a launcher request can wait here. */
    public byte[] openDocument(String title, String[] patterns) {
        if (android.os.Looper.myLooper() == android.os.Looper.getMainLooper()) return UNAVAILABLE;
        DocumentRequest request = new DocumentRequest(patterns);
        if (!document.compareAndSet(null, request)) return UNAVAILABLE;
        if (destroyed) {
            finishDocument(request, null);
            return null;
        }
        runOnUiThread(() -> {
            if (document.get() != request) return;
            if (isFinishing()) {
                finishDocument(request, null);
                return;
            }
            Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT)
                .addCategory(Intent.CATEGORY_OPENABLE)
                .setType("*/*")
                .putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true)
                .putExtra(Intent.EXTRA_TITLE, title);
            if (patterns != null && java.util.Arrays.asList(patterns).contains("*.cue"))
                Toast.makeText(this, "For a CUE disc, select its CUE and BIN files together.", Toast.LENGTH_LONG).show();
            try {
                startActivityForResult(intent, OPEN_DOCUMENT);
            } catch (RuntimeException error) {
                finishDocument(request, UNAVAILABLE);
            }
        });
        try {
            return request.result.get();
        } catch (InterruptedException error) {
            Thread.currentThread().interrupt();
            finishDocument(request, null);
        } catch (ExecutionException error) {
            finishDocument(request, null);
        }
        return null;
    }

    @Override protected void onActivityResult(int code, int result, Intent intent) {
        super.onActivityResult(code, result, intent);
        if (code != OPEN_DOCUMENT) return;
        DocumentRequest request = document.get();
        if (request == null) return;
        ArrayList<Uri> selected = new ArrayList<>();
        if (result == RESULT_OK && intent != null) {
            android.content.ClipData clips = intent.getClipData();
            if (clips != null) {
                for (int i = 0; i < clips.getItemCount(); ++i) selected.add(clips.getItemAt(i).getUri());
            } else if (intent.getData() != null) selected.add(intent.getData());
        }
        if (selected.isEmpty()) {
            finishDocument(request, null);
            return;
        }
        new Thread(() -> {
            try {
                File file = copySelection(selected, request.patterns);
                finishDocument(request, file.getAbsolutePath().getBytes(StandardCharsets.UTF_8));
            } catch (Exception error) {
                documentError(request, error.getMessage() != null ? error.getMessage() : "The file could not be imported.");
            }
        }, "recomp-document-import").start();
    }

    private void finishDocument(DocumentRequest request, byte[] path) {
        if (document.compareAndSet(request, null)) request.result.complete(path);
    }

    private void documentError(DocumentRequest request, String message) {
        runOnUiThread(() -> {
            if (document.get() != request) return;
            Toast.makeText(this, message, Toast.LENGTH_LONG).show();
            finishDocument(request, null);
        });
    }

    private String documentName(Uri uri) throws IOException {
        String name = null;
        try (Cursor cursor = getContentResolver().query(uri,
                new String[]{OpenableColumns.DISPLAY_NAME}, null, null, null)) {
            if (cursor != null && cursor.moveToFirst()) name = cursor.getString(0);
        }
        if (name == null || name.isEmpty() || !new File(name).getName().equals(name) || name.indexOf('\\') >= 0 ||
                ".".equals(name) || "..".equals(name) || name.chars().anyMatch(Character::isISOControl)) {
            throw new IOException("The document has no usable file name.");
        }
        return name;
    }

    private static boolean matches(String name, String[] patterns) {
        if (patterns == null || patterns.length == 0) return true;
        String lower = name.toLowerCase(Locale.ROOT);
        int dot = lower.lastIndexOf('.');
        for (String pattern : patterns) {
            if (pattern == null) continue;
            if ("*".equals(pattern) || "*.*".equals(pattern)) return true;
            if (dot >= 0 && pattern.startsWith("*.") &&
                    lower.substring(dot).equals(pattern.substring(1).toLowerCase(Locale.ROOT))) return true;
        }
        return false;
    }

    private File copyDocument(Uri uri, String name) throws Exception {
        File imports = new File(getFilesDir(), "imported-documents");
        if (!imports.isDirectory() && !imports.mkdir())
            throw new IOException("Cannot open app storage for imports.");
        File staged = File.createTempFile("document-", ".pending", imports);
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            try (InputStream input = getContentResolver().openInputStream(uri);
                 FileOutputStream output = new FileOutputStream(staged)) {
                if (input == null) throw new IOException("Cannot read the selected document.");
                byte[] buffer = new byte[64 * 1024];
                for (int size; (size = input.read(buffer)) != -1;) {
                    output.write(buffer, 0, size);
                    digest.update(buffer, 0, size);
                }
            }
            StringBuilder identity = new StringBuilder(64);
            for (byte value : digest.digest()) {
                identity.append(Character.forDigit((value >> 4) & 15, 16));
                identity.append(Character.forDigit(value & 15, 16));
            }
            File content = new File(imports, identity.toString());
            if (!content.isDirectory() && !content.mkdir()) throw new IOException("Cannot prepare the imported file.");
            File output = new File(content, name);
            if (!output.isFile() && !staged.renameTo(output))
                throw new IOException("Cannot finish importing the selected file.");
            return output;
        } finally {
            staged.delete();
        }
    }

    private File copySelection(ArrayList<Uri> selected, String[] patterns) throws Exception {
        if (selected.size() == 1) {
            String name = documentName(selected.get(0));
            if (!matches(name, patterns)) throw new IOException("Choose a supported file.");
            if (name.toLowerCase(Locale.ROOT).endsWith(".cue"))
                throw new IOException("Select the CUE and its BIN files together, or select a CD ZIP.");
            return copyDocument(selected.get(0), name);
        }
        if (selected.size() > 128) throw new IOException("Too many disc files selected.");
        ArrayList<String> names = new ArrayList<>();
        HashSet<String> unique = new HashSet<>();
        String cue = null;
        for (Uri uri : selected) {
            String name = documentName(uri);
            if (!unique.add(name.toLowerCase(Locale.ROOT))) throw new IOException("Disc file names must be unique.");
            names.add(name);
            if (name.toLowerCase(Locale.ROOT).endsWith(".cue") && matches(name, patterns)) {
                if (cue != null) throw new IOException("Select one CUE disc at a time.");
                cue = name;
            }
        }
        if (cue == null) throw new IOException("Select one file, or a CUE with its BIN files.");
        File imports = new File(getFilesDir(), "imported-documents");
        if (!imports.isDirectory() && !imports.mkdir()) throw new IOException("Cannot open import storage.");
        File disc = new File(imports, "disc-" + java.util.UUID.randomUUID());
        if (!disc.mkdir()) throw new IOException("Cannot prepare disc storage.");
        boolean complete = false;
        try {
            for (int i = 0; i < selected.size(); ++i) {
                try (InputStream input = getContentResolver().openInputStream(selected.get(i));
                     FileOutputStream output = new FileOutputStream(new File(disc, names.get(i)))) {
                    if (input == null) throw new IOException("Cannot read a selected disc file.");
                    byte[] buffer = new byte[64 * 1024];
                    for (int size; (size = input.read(buffer)) != -1;) output.write(buffer, 0, size);
                }
            }
            complete = true;
            return new File(disc, cue);
        } finally {
            if (!complete) {
                for (String name : names) new File(disc, name).delete();
                disc.delete();
            }
        }
    }

    @Override protected void onDestroy() {
        // SDL joins the caller of openDocument. Release it before joining.
        destroyed = true;
        DocumentRequest pending = document.getAndSet(null);
        if (pending != null) pending.result.complete(null);
        super.onDestroy();
    }
}

package cd.congo.search;

import android.Manifest;
import android.content.pm.PackageManager;
import android.webkit.GeolocationPermissions;
import android.webkit.PermissionRequest;

import java.util.ArrayList;
import java.util.List;

/**
 * Caméra, micro et position : chaque site doit demander, et la réponse est retenue pour ce site
 * (jamais en navigation privée). Vient ensuite, si besoin, la permission d'Android elle-même.
 */
final class SitePermissions {
    static final int REQUEST_NOTIFICATIONS = 60;
    private static final int REQUEST_MEDIA = 61;
    private static final int REQUEST_LOCATION = 62;

    private final MainActivity a;
    private PermissionRequest mediaRequest;
    private List<String> mediaResources;
    private Sheet mediaSheet;
    private String locationOrigin;
    private GeolocationPermissions.Callback locationCallback;
    private Sheet locationSheet;

    SitePermissions(MainActivity activity) {
        a = activity;
    }

    // ------------------------------------------------------------------ caméra et micro

    void media(PermissionRequest request) {
        boolean camera = false;
        boolean mic = false;
        for (String resource : request.getResources()) {
            if (PermissionRequest.RESOURCE_VIDEO_CAPTURE.equals(resource)) {
                camera = true;
            } else if (PermissionRequest.RESOURCE_AUDIO_CAPTURE.equals(resource)) {
                mic = true;
            }
        }
        if ((!camera && !mic) || mediaRequest != null) {
            request.deny();  // ressource non proposée (lecture protégée, MIDI) ou autre demande déjà en cours
            return;
        }
        String origin = Urls.origin(request.getOrigin() == null ? null : request.getOrigin().toString());
        if (origin == null) {
            request.deny();
            return;
        }
        int cameraChoice = camera ? a.store.permission(origin, Store.CAMERA) : 1;
        int micChoice = mic ? a.store.permission(origin, Store.MIC) : 1;
        if (cameraChoice == 0 || micChoice == 0) {
            request.deny();
            return;
        }
        mediaRequest = request;
        mediaResources = new ArrayList<>();
        if (camera) {
            mediaResources.add(PermissionRequest.RESOURCE_VIDEO_CAPTURE);
        }
        if (mic) {
            mediaResources.add(PermissionRequest.RESOURCE_AUDIO_CAPTURE);
        }
        if (cameraChoice == 1 && micChoice == 1) {
            askAndroidForMedia();
            return;
        }
        final boolean wantsCamera = camera;
        final boolean wantsMic = mic;
        String what = camera && mic ? "votre caméra et votre micro" : camera ? "votre caméra" : "votre micro";
        Sheet sheet = new Sheet(a);
        mediaSheet = sheet;
        sheet.title(Urls.site(Urls.host(origin)) + " souhaite utiliser " + what);
        sheet.message(a.privateMode ? "Votre réponse vaut pour cette fois seulement." : "Votre réponse sera retenue pour ce site. Vous pourrez la changer depuis le cadenas de la barre d'adresse.");
        sheet.onDismiss = () -> {
            mediaSheet = null;
            denyMedia();
        };
        sheet.buttons("Refuser", () -> {
            mediaSheet = null;
            remember(origin, wantsCamera, wantsMic, 0);
            denyMedia();
        }, "Autoriser", () -> {
            mediaSheet = null;
            remember(origin, wantsCamera, wantsMic, 1);
            askAndroidForMedia();
        });
        sheet.show();
    }

    private void remember(String origin, boolean camera, boolean mic, int choice) {
        if (a.privateMode) {
            return;
        }
        if (camera) {
            a.store.setPermission(origin, Store.CAMERA, choice);
        }
        if (mic) {
            a.store.setPermission(origin, Store.MIC, choice);
        }
    }

    private void askAndroidForMedia() {
        List<String> missing = new ArrayList<>();
        if (mediaResources.contains(PermissionRequest.RESOURCE_VIDEO_CAPTURE) && a.checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
            missing.add(Manifest.permission.CAMERA);
        }
        if (mediaResources.contains(PermissionRequest.RESOURCE_AUDIO_CAPTURE) && a.checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            missing.add(Manifest.permission.RECORD_AUDIO);
        }
        if (missing.isEmpty()) {
            grantMedia();
        } else {
            a.requestPermissions(missing.toArray(new String[0]), REQUEST_MEDIA);
        }
    }

    /** Accorde à la page ce qu'Android a accordé à l'application. */
    private void grantMedia() {
        PermissionRequest request = mediaRequest;
        List<String> wanted = mediaResources;
        mediaRequest = null;
        mediaResources = null;
        if (request == null) {
            return;
        }
        List<String> granted = new ArrayList<>();
        if (wanted.contains(PermissionRequest.RESOURCE_VIDEO_CAPTURE) && a.checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
            granted.add(PermissionRequest.RESOURCE_VIDEO_CAPTURE);
        }
        if (wanted.contains(PermissionRequest.RESOURCE_AUDIO_CAPTURE) && a.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
            granted.add(PermissionRequest.RESOURCE_AUDIO_CAPTURE);
        }
        try {
            if (granted.isEmpty()) {
                request.deny();
            } else {
                request.grant(granted.toArray(new String[0]));
            }
        } catch (RuntimeException ignored) {
            // La page a retiré sa demande entre-temps.
        }
    }

    private void denyMedia() {
        PermissionRequest request = mediaRequest;
        mediaRequest = null;
        mediaResources = null;
        if (request != null) {
            try {
                request.deny();
            } catch (RuntimeException ignored) {
                // Demande déjà retirée.
            }
        }
    }

    /** La page a retiré sa demande. */
    void cancel(PermissionRequest request) {
        if (request == mediaRequest) {
            mediaRequest = null;
            mediaResources = null;
            Sheet sheet = mediaSheet;
            mediaSheet = null;
            if (sheet != null) {
                sheet.dismissQuietly();
            }
        }
    }

    // ------------------------------------------------------------------ position

    void location(String origin, GeolocationPermissions.Callback callback) {
        String site = Urls.origin(origin);
        if (site == null || locationCallback != null) {
            callback.invoke(origin, false, false);
            return;
        }
        int choice = a.store.permission(site, Store.LOCATION);
        if (choice == 0) {
            callback.invoke(origin, false, false);
            return;
        }
        locationOrigin = origin;
        locationCallback = callback;
        if (choice == 1) {
            askAndroidForLocation();
            return;
        }
        Sheet sheet = new Sheet(a);
        locationSheet = sheet;
        sheet.title(Urls.site(Urls.host(site)) + " souhaite connaître votre position");
        sheet.message(a.privateMode ? "Votre réponse vaut pour cette fois seulement." : "Votre réponse sera retenue pour ce site. Vous pourrez la changer depuis le cadenas de la barre d'adresse.");
        sheet.onDismiss = () -> {
            locationSheet = null;
            answerLocation(false);
        };
        sheet.buttons("Refuser", () -> {
            locationSheet = null;
            if (!a.privateMode) {
                a.store.setPermission(site, Store.LOCATION, 0);
            }
            answerLocation(false);
        }, "Autoriser", () -> {
            locationSheet = null;
            if (!a.privateMode) {
                a.store.setPermission(site, Store.LOCATION, 1);
            }
            askAndroidForLocation();
        });
        sheet.show();
    }

    private void askAndroidForLocation() {
        boolean fine = a.checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED;
        boolean coarse = a.checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED;
        if (fine || coarse) {
            answerLocation(true);
        } else {
            a.requestPermissions(new String[]{Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION}, REQUEST_LOCATION);
        }
    }

    private void answerLocation(boolean allow) {
        GeolocationPermissions.Callback callback = locationCallback;
        String origin = locationOrigin;
        locationCallback = null;
        locationOrigin = null;
        if (callback != null) {
            callback.invoke(origin, allow, false);
        }
    }

    void cancelLocation() {
        locationCallback = null;
        locationOrigin = null;
        Sheet sheet = locationSheet;
        locationSheet = null;
        if (sheet != null) {
            sheet.dismissQuietly();
        }
    }

    // ------------------------------------------------------------------ réponses d'Android

    void onResult(int request, String[] permissions, int[] results) {
        if (request == REQUEST_MEDIA) {
            grantMedia();
        } else if (request == REQUEST_LOCATION) {
            boolean allowed = false;
            for (int result : results) {
                allowed |= result == PackageManager.PERMISSION_GRANTED;
            }
            answerLocation(allowed);
        }
    }

    void cancelAll() {
        denyMedia();
        answerLocation(false);
    }
}

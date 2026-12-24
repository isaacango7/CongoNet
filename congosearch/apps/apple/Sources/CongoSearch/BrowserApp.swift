import SwiftUI
import WebKit
#if os(iOS)
import UIKit
#endif
import CryptoKit
import Security

struct BrowserTab: Identifiable, Codable, Equatable {
    let id: UUID
    var title: String
    var url: String
    var isPrivate: Bool = false
    init(id: UUID = UUID(), title: String = "Nouvel onglet", url: String = "", isPrivate: Bool = false) {
        self.id = id; self.title = title; self.url = url; self.isPrivate = isPrivate
    }
}

@MainActor final class BrowserModel: ObservableObject {
    @Published var tabs: [BrowserTab] = [BrowserTab()]
    @Published var selectedID: UUID
    @Published var profile = "Personnel"
    // Remains nil until a real CongoNet authentication flow supplies an account.
    @Published var authenticatedAccount: String? = nil
    @Published var address = ""
    @Published var history: [String]
    @Published var bookmarks: [String]
    @Published var downloads: [String] = []
    @Published var error = ""
    @Published var isLoading = false
    @Published var navigationError: String?
    weak var activeWebView: WKWebView?
    private let defaults = UserDefaults.standard
    var selected: BrowserTab { tabs.first(where: { $0.id == selectedID }) ?? tabs[0] }
    var profileUUID: UUID {
        let key = "congo.profile.uuid." + profile
        if let stored = defaults.string(forKey: key), let id = UUID(uuidString: stored) { return id }
        let id = UUID(); defaults.set(id.uuidString, forKey: key); return id
    }

    init() {
        let savedProfile = UserDefaults.standard.string(forKey: "congo.profile") ?? "Personnel"
        self.profile = savedProfile
        let id = UserDefaults.standard.string(forKey: "congo.selected") .flatMap(UUID.init(uuidString:)) ?? UUID()
        self.selectedID = id
        self.history = UserDefaults.standard.stringArray(forKey: "congo.history." + savedProfile) ?? []
        self.bookmarks = UserDefaults.standard.stringArray(forKey: "congo.bookmarks." + savedProfile) ?? []
        let restored = (try? JSONDecoder().decode([BrowserTab].self, from: UserDefaults.standard.data(forKey: "congo.tabs." + savedProfile) ?? Data())) ?? []
        self.tabs = restored.isEmpty ? [BrowserTab(id: id)] : restored.filter { !$0.isPrivate }
        if !self.tabs.contains(where: { $0.id == id }) { self.selectedID = self.tabs[0].id }
    }

    func open(_ input: String) {
        let value = input.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !value.isEmpty else { return }
        navigationError = nil
        isLoading = true
        let target: String
        if value.contains(" ") || (!value.contains(".") && !value.hasPrefix("http")) {
            target = "https://congo.cd/search?q=" + (value.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) ?? value)
        } else { target = value.contains("://") ? value : "https://" + value }
        guard let url = URL(string: target), ["http", "https"].contains(url.scheme?.lowercased() ?? "") else { error = "Adresse invalide"; return }
        updateSelected { $0.url = url.absoluteString; $0.title = url.host ?? "CongoSearch" }
        address = url.absoluteString
        if !selected.isPrivate {
            history.removeAll { $0 == url.absoluteString }; history.insert(url.absoluteString, at: 0); history = Array(history.prefix(500))
            defaults.set(history, forKey: "congo.history." + profile)
        }
        save()
    }
    func goHome() { isLoading = false; navigationError = nil; updateSelected { $0.url = ""; $0.title = "Nouvel onglet" }; address = "" }
    func retryNavigation() { navigationError = nil; isLoading = true; activeWebView?.reload() }
    func navigationDidStart() { navigationError = nil; isLoading = true }
    func navigationDidFinish() { isLoading = false; navigationError = nil }
    func navigationDidFail() { isLoading = false; navigationError = "Impossible de joindre cette page. Vérifie ta connexion au réseau CongoNet, puis réessaie." }
    func newTab(privateMode: Bool = false) { let tab = BrowserTab(isPrivate: privateMode); tabs.append(tab); selectedID = tab.id; address = ""; save() }
    func close(_ id: UUID) { tabs.removeAll { $0.id == id }; if tabs.isEmpty { tabs = [BrowserTab()] }; if !tabs.contains(where: { $0.id == selectedID }) { selectedID = tabs[0].id }; address = selected.url; save() }
    func select(_ tab: BrowserTab) { selectedID = tab.id; address = tab.url; save() }
    func setProfile(_ value: String) { profile = value; defaults.set(value, forKey: "congo.profile"); history = defaults.stringArray(forKey: "congo.history." + value) ?? []; bookmarks = defaults.stringArray(forKey: "congo.bookmarks." + value) ?? []; tabs = (try? JSONDecoder().decode([BrowserTab].self, from: defaults.data(forKey: "congo.tabs." + value) ?? Data())) ?? [BrowserTab()]; if tabs.isEmpty { tabs = [BrowserTab()] }; selectedID = tabs[0].id; address = selected.url }
    func toggleBookmark() { guard !selected.url.isEmpty else { return }; if bookmarks.contains(selected.url) { bookmarks.removeAll { $0 == selected.url } } else { bookmarks.insert(selected.url, at: 0) }; defaults.set(bookmarks, forKey: "congo.bookmarks." + profile) }
    func recordDownload(_ name: String) { downloads.insert(name, at: 0) }
    func updateSelected(_ body: (inout BrowserTab) -> Void) { guard let index = tabs.firstIndex(where: { $0.id == selectedID }) else { return }; body(&tabs[index]); save() }
    private func save() { defaults.set(try? JSONEncoder().encode(tabs.filter { !$0.isPrivate }), forKey: "congo.tabs." + profile); defaults.set(selectedID.uuidString, forKey: "congo.selected") }
}

@main struct CongoSearchApp: App {
    @StateObject private var model = BrowserModel()
    var body: some Scene { WindowGroup { BrowserView(model: model).preferredColorScheme(.none) } }
}

struct BrowserView: View {
    @ObservedObject var model: BrowserModel
    @Environment(\.colorScheme) private var colorScheme
    @State private var query = ""
    @State private var showSuggestions = false
    @State private var showTabs = false
    @State private var showAccount = false
    @State private var showMore = false
    private let ink = Color(red: 0.95, green: 0.96, blue: 0.97)
    private let muted = Color(red: 0.65, green: 0.68, blue: 0.70)
    private let panel = Color(red: 0.10, green: 0.12, blue: 0.13)
    private var chromeBackground: Color { colorScheme == .light ? Color(red: 0.96, green: 0.97, blue: 0.98) : Color(red: 0.035, green: 0.043, blue: 0.05) }
    private var chromeForeground: Color { colorScheme == .light ? Color(red: 0.10, green: 0.12, blue: 0.14) : Color(red: 0.95, green: 0.96, blue: 0.97) }
    private var chromeField: Color { colorScheme == .light ? Color(red: 0.89, green: 0.91, blue: 0.93) : Color(red: 0.14, green: 0.16, blue: 0.17) }
    var body: some View {
        VStack(spacing: 0) {
            if model.selected.url.isEmpty {
                EmptyView()
            } else {
                ScrollView(.horizontal, showsIndicators: false) { HStack(spacing: 7) { ForEach(model.tabs) { tab in Button(tab.title + (tab.isPrivate ? " · Privé" : "")) { model.select(tab) }.buttonStyle(PlainButtonStyle()).foregroundColor(tab.id == model.selectedID ? chromeForeground : muted).padding(.horizontal, 13).padding(.vertical, 8).background(tab.id == model.selectedID ? (colorScheme == .light ? Color.white : Color(red: 0.16, green: 0.18, blue: 0.19)) : .clear).cornerRadius(12).contextMenu { Button("Fermer l’onglet") { model.close(tab.id) } } }; Button("＋") { model.newTab() }.foregroundColor(chromeForeground) }.padding(10) }.background(chromeBackground)
                HStack(spacing: 12) {
                    Button("‹") { model.activeWebView?.goBack() }.foregroundColor(chromeForeground)
                    Button("›") { model.activeWebView?.goForward() }.foregroundColor(chromeForeground)
                    TextField("Rechercher ou saisir une adresse", text: $query, onCommit: { model.open(query); showSuggestions = false }).textFieldStyle(PlainTextFieldStyle()).font(.system(size: 14)).foregroundColor(chromeForeground).padding(.horizontal, 15).padding(.vertical, 11).background(chromeField).cornerRadius(22).onChange(of: query) { _ in showSuggestions = !query.isEmpty }
                    if let account = model.authenticatedAccount {
                        Button(action: { showAccount.toggle() }) { Text(String(account.prefix(1)).uppercased()).font(.system(size: 13, weight: .medium)).foregroundColor(.white).frame(width: 30, height: 30).background(Color(red: 0.12, green: 0.48, blue: 0.43)).clipShape(Circle()) }.buttonStyle(PlainButtonStyle())
                            .popover(isPresented: $showAccount, arrowEdge: .bottom) { accountPopover.frame(width: 280).padding(16).background(panel) }
                    } else {
                        Button("Connexion") { model.open("compte.congo.cd") }.buttonStyle(PlainButtonStyle()).foregroundColor(chromeForeground)
                    }
                    Button(action: { showMore.toggle() }) { Image(systemName: "ellipsis").foregroundColor(chromeForeground).frame(width: 30, height: 30) }.buttonStyle(PlainButtonStyle())
                        .popover(isPresented: $showMore, arrowEdge: .bottom) { morePopover.frame(width: 250).padding(12).background(panel) }
                }.padding(.horizontal, 15).padding(.vertical, 9).background(chromeBackground)
            }
            if model.selected.url.isEmpty {
                ZStack(alignment: .top) {
                    GeometryReader { backgroundGeometry in
                        ZStack(alignment: .topLeading) {
                            Color(red: 0.035, green: 0.043, blue: 0.05)
                            Ellipse().fill(LinearGradient(gradient: Gradient(colors: [Color(red: 0.16, green: 0.18, blue: 0.20), Color(red: 0.05, green: 0.06, blue: 0.07)]), startPoint: .topLeading, endPoint: .bottomTrailing)).frame(width: backgroundGeometry.size.width * 1.2, height: 760).offset(x: backgroundGeometry.size.width * 0.08, y: -620)
                            Ellipse().fill(Color(red: 0.075, green: 0.085, blue: 0.095)).frame(width: backgroundGeometry.size.width * 0.9, height: 680).rotationEffect(.degrees(-18)).offset(x: -backgroundGeometry.size.width * 0.36, y: -360)
                            Ellipse().fill(Color.black.opacity(0.24)).frame(width: backgroundGeometry.size.width * 0.98, height: 430).rotationEffect(.degrees(-12)).offset(x: backgroundGeometry.size.width * 0.7, y: 400)
                        }.frame(width: backgroundGeometry.size.width, height: backgroundGeometry.size.height).clipped()
                    }.ignoresSafeArea()
                    GeometryReader { geometry in
                      ScrollView {
                        VStack(spacing: 23) {
                            HStack(spacing: 0) { Text("CongoNet").foregroundColor(.white); Text("Search").foregroundColor(Color(white: 0.62)) }.font(.system(size: 58, weight: .bold, design: .rounded)).padding(.top, 100)
                            VStack(alignment: .leading, spacing: 8) {
                                HStack(spacing: 14) { Image(systemName: "magnifyingglass").foregroundColor(ink.opacity(0.9)); ZStack(alignment: .leading) { if query.isEmpty { Text("Rechercher ou saisir une adresse").foregroundColor(muted) }; TextField("", text: $query, onCommit: { model.open(query); showSuggestions = false }).textFieldStyle(PlainTextFieldStyle()).font(.system(size: 17)).foregroundColor(ink) }; Spacer(minLength: 4); Image(systemName: "mic.fill").foregroundColor(ink.opacity(0.9)); Image(systemName: "camera.viewfinder").foregroundColor(ink.opacity(0.9)); Button(action: { model.open(query); showSuggestions = false }) { Image(systemName: "arrow.right").font(.system(size: 17, weight: .semibold)).foregroundColor(ink).frame(width: 30, height: 30).contentShape(Rectangle()) }.buttonStyle(PlainButtonStyle()).help("Lancer la recherche") }.padding(.horizontal, 22).padding(.vertical, 19).background(Color(red: 0.14, green: 0.16, blue: 0.17)).cornerRadius(34)
                                if showSuggestions { ForEach(suggestions(for: query), id: \.self) { suggestion in Button(suggestion) { model.open(suggestion); showSuggestions = false }.foregroundColor(ink).padding(9) }.frame(maxWidth: .infinity, alignment: .leading).background(panel).cornerRadius(15) }
                            }.frame(width: geometry.size.width * 0.5)
                            HStack(spacing: 14) { Button("⌕  Mode IA") { model.open("https://ai.congo.cd:8444") }.buttonStyle(PlainButtonStyle()).foregroundColor(ink).frame(maxWidth: .infinity).padding(16).background(panel).cornerRadius(28); Button("♧  Navigation privée") { model.newTab(privateMode: true) }.buttonStyle(PlainButtonStyle()).foregroundColor(ink).frame(maxWidth: .infinity).padding(16).background(panel).cornerRadius(28) }.frame(width: geometry.size.width * 0.5)
                            HStack(spacing: 18) { service("magnifyingglass", "CongoSearch", "congo.cd", Color(red: 0.12, green: 0.82, blue: 0.72)); service("bubble.left.and.bubble.right.fill", "CongoChat", "congochat.congo.cd", Color(red: 0.27, green: 0.88, blue: 0.76)); service("play.rectangle.fill", "MyTube", "mytube.congo.cd", Color(red: 0.96, green: 0.25, blue: 0.27)); service("graduationcap.fill", "Students", "students.congo.cd", Color(red: 0.45, green: 0.72, blue: 0.98)); service("square.grid.3x3.fill", "Plus", "congo.cd", Color(white: 0.88)) }.padding(.vertical, 20).padding(.horizontal, 24).background(panel).cornerRadius(26).frame(width: geometry.size.width * 0.5)
                            HStack { Text("Pour vous").font(.system(size: 25, weight: .bold)).foregroundColor(ink); Spacer(); Button("Plus d’actualités  ›") { model.open("congo.cd/search?q=actualités") }.buttonStyle(PlainButtonStyle()).font(.system(size: 14)).foregroundColor(muted).padding(.horizontal, 14).padding(.vertical, 9).background(panel).cornerRadius(22) }.frame(width: geometry.size.width * 0.5)
                            VStack(spacing: 13) { newsCard("Ligue des Nations – L’Espagne renverse la Croatie pour filer en quarts de finale", "Eurosport · 10h", "sportscourt.fill", imageName: "spain-croatia"); newsCard("Actualité | CAN U23 2027 : les Léopards renversent la Mauritanie et se relancent", "africatopsports.com · 6h", "sportscourt.fill", imageName: "can-u23"); newsCard("MyTube lance de nouveaux outils pour les créateurs", "mytube.congo.cd · 12h", "video.fill") }.frame(width: geometry.size.width * 0.5)
                        }.padding(.horizontal, 32).padding(.bottom, 40).frame(width: geometry.size.width)
                      }
                    }
                    homeToolbar
                }
            } else {
                webPageContent
            }
        }.frame(maxWidth: .infinity, maxHeight: .infinity).background(Color.black)
         .onChange(of: model.selectedID) { _ in query = model.selected.url }
         .onChange(of: model.profile) { _ in query = model.selected.url }
         .alert(isPresented: Binding(get: { !model.error.isEmpty }, set: { if !$0 { model.error = "" } })) { Alert(title: Text("CongoSearch"), message: Text(model.error), dismissButton: .default(Text("Fermer"))) }
    }

    private var webPageContent: some View {
        WebPage(model: model, tab: model.selected, profileID: model.profileUUID)
            .id(model.profileUUID.uuidString + model.selected.id.uuidString)
            .overlay(loadingIndicator, alignment: .top)
            .overlay(navigationErrorOverlay)
    }

    @ViewBuilder private var loadingIndicator: some View {
        if model.isLoading {
            HStack(spacing: 10) {
                ProgressView().progressViewStyle(CircularProgressViewStyle(tint: chromeForeground))
                Text("Chargement de la page…").font(.system(size: 13, weight: .medium)).foregroundColor(chromeForeground)
            }
            .padding(.horizontal, 16).padding(.vertical, 11)
            .background(chromeBackground.opacity(0.96)).clipShape(Capsule()).padding(.top, 22)
        }
    }

    @ViewBuilder private var navigationErrorOverlay: some View {
        if let message = model.navigationError {
            VStack(spacing: 15) {
                Image(systemName: "wifi.exclamationmark").font(.system(size: 36)).foregroundColor(chromeForeground)
                Text("Cette page ne répond pas").font(.system(size: 22, weight: .semibold)).foregroundColor(chromeForeground)
                Text(message).font(.system(size: 15)).foregroundColor(muted).multilineTextAlignment(.center).frame(maxWidth: 420)
                HStack(spacing: 12) {
                    Button("Réessayer") { model.retryNavigation() }.buttonStyle(PlainButtonStyle()).foregroundColor(chromeForeground).padding(.horizontal, 18).padding(.vertical, 10).background(chromeField).cornerRadius(18)
                    Button("Accueil") { model.goHome(); query = "" }.buttonStyle(PlainButtonStyle()).foregroundColor(chromeForeground).padding(.horizontal, 18).padding(.vertical, 10).background(chromeField).cornerRadius(18)
                }
            }.padding(30).frame(maxWidth: .infinity, maxHeight: .infinity).background(chromeBackground)
        }
    }

    private func suggestions(for value: String) -> [String] {
        guard !value.isEmpty else { return [] }
        return (["congo.cd", "congochat.congo.cd", "mytube.congo.cd", "students.congo.cd", "compte.congo.cd"].filter { $0.localizedCaseInsensitiveContains(value) } + [value]).prefix(5).map { $0 }
    }
    private func control(_ symbol: String, label: String, action: @escaping () -> Void) -> some View { Button(action: action) { Image(systemName: symbol).font(.system(size: 19, weight: .medium)).foregroundColor(chromeForeground).frame(width: 38, height: 38).contentShape(Rectangle()) }.buttonStyle(PlainButtonStyle()).help(label) }
    private var homeToolbar: some View {
        HStack(spacing: 15) {
            control("house", label: "Accueil") { model.goHome(); query = ""; showSuggestions = false }
            Spacer(minLength: 20)
            if let account = model.authenticatedAccount {
                Button(action: { showAccount.toggle() }) { Text(String(account.prefix(1)).uppercased()).font(.system(size: 14, weight: .medium)).foregroundColor(.white).frame(width: 34, height: 34).background(Color(red: 0.12, green: 0.48, blue: 0.43)).clipShape(Circle()) }.buttonStyle(PlainButtonStyle()).help("Compte Congolais")
                    .popover(isPresented: $showAccount, arrowEdge: .bottom) { accountPopover.frame(width: 280).padding(16).background(panel) }
            } else {
            Button("Connexion") { model.open("compte.congo.cd") }.buttonStyle(PlainButtonStyle()).font(.system(size: 14, weight: .medium)).foregroundColor(chromeForeground)
            }
            Button(action: { showTabs.toggle() }) { Text("\(model.tabs.count)").font(.system(size: 13, weight: .semibold)).foregroundColor(chromeForeground).frame(width: 36, height: 34).overlay(RoundedRectangle(cornerRadius: 8).stroke(chromeForeground.opacity(0.8), lineWidth: 1.5)) }.buttonStyle(PlainButtonStyle()).help("Onglets ouverts")
                .popover(isPresented: $showTabs, arrowEdge: .bottom) { tabsPopover.frame(width: 300).padding(12).background(panel) }
            Button(action: { showMore.toggle() }) { Image(systemName: "ellipsis").font(.system(size: 19, weight: .semibold)).foregroundColor(chromeForeground).frame(width: 34, height: 38) }.buttonStyle(PlainButtonStyle()).help("Menu")
                .popover(isPresented: $showMore, arrowEdge: .bottom) { morePopover.frame(width: 250).padding(12).background(panel) }
        }.frame(maxWidth: .infinity).padding(.horizontal, 27).frame(height: 54).background(chromeBackground)
    }
    private var accountPopover: some View { VStack(alignment: .leading, spacing: 12) { Text("Compte Congolais").font(.system(size: 17, weight: .semibold)).foregroundColor(ink); Text("Connectez-vous pour utiliser votre compte congolais dans le navigateur.").font(.system(size: 13)).foregroundColor(muted).fixedSize(horizontal: false, vertical: true); Button(action: { showAccount = false; model.open("compte.congo.cd") }) { Label("Se connecter avec un compte congolais", systemImage: "person.crop.circle.badge.checkmark").frame(maxWidth: .infinity, alignment: .leading) }.buttonStyle(PlainButtonStyle()).foregroundColor(ink).padding(10).background(Color.white.opacity(0.08)).cornerRadius(12); Text("Profil local : \(model.profile)").font(.system(size: 12)).foregroundColor(muted) } }
    private var tabsPopover: some View { VStack(alignment: .leading, spacing: 8) { Text("Onglets ouverts").font(.system(size: 15, weight: .semibold)).foregroundColor(ink); ForEach(model.tabs) { tab in Button(action: { model.select(tab); showTabs = false }) { Text(tab.title.isEmpty ? "Nouvel onglet" : tab.title).lineLimit(1).frame(maxWidth: .infinity, alignment: .leading) }.buttonStyle(PlainButtonStyle()).foregroundColor(ink).padding(8).background(Color.white.opacity(tab.id == model.selectedID ? 0.10 : 0.03)).cornerRadius(9) }; Button("＋  Nouvel onglet") { model.newTab(); showTabs = false }.buttonStyle(PlainButtonStyle()).foregroundColor(ink).padding(.top, 5) } }
    private var morePopover: some View { VStack(alignment: .leading, spacing: 5) { popoverAction("Nouvel onglet privé", icon: "eye.slash") { model.newTab(privateMode: true); showMore = false }; popoverAction("Historique", icon: "clock") { model.error = model.history.prefix(12).joined(separator: "\n"); showMore = false }; popoverAction("Favoris", icon: "star") { model.error = model.bookmarks.joined(separator: "\n"); showMore = false }; popoverAction("Téléchargements", icon: "arrow.down.circle") { model.error = model.downloads.joined(separator: "\n"); showMore = false } } }
    private func popoverAction(_ title: String, icon: String, action: @escaping () -> Void) -> some View { Button(action: action) { Label(title, systemImage: icon).frame(maxWidth: .infinity, alignment: .leading).padding(9) }.buttonStyle(PlainButtonStyle()).foregroundColor(ink) }
    private func service(_ icon: String, _ name: String, _ url: String, _ tint: Color) -> some View { Button(action: { model.open(url) }) { VStack(spacing: 9) { Image(systemName: icon).font(.system(size: 22, weight: .semibold)).foregroundColor(tint).frame(width: 56, height: 56).background(tint.opacity(0.10)).clipShape(Circle()); Text(name).font(.system(size: 13)).foregroundColor(ink) }.frame(maxWidth: .infinity, minHeight: 92) }.buttonStyle(PlainButtonStyle()) }
    private func articleThumbnail(_ name: String) -> Image {
        guard let url = Bundle.main.url(forResource: name, withExtension: "jpeg") else { return Image(systemName: "photo") }
#if os(macOS)
        guard let bitmap = NSImage(contentsOf: url) else { return Image(systemName: "photo") }
        return Image(nsImage: bitmap)
#elseif os(iOS)
        guard let bitmap = UIImage(contentsOfFile: url.path) else { return Image(systemName: "photo") }
        return Image(uiImage: bitmap)
#else
        return Image(systemName: "photo")
#endif
    }
    private func newsCard(_ title: String, _ source: String, _ icon: String, imageName: String? = nil) -> some View { Button(action: { model.open("congo.cd/search?q=" + (title.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) ?? title)) }) { HStack(spacing: 18) { VStack(alignment: .leading, spacing: 14) { Text(title).font(.system(size: 19)).foregroundColor(ink).multilineTextAlignment(.leading); Text(source).font(.system(size: 13)).foregroundColor(muted) }; Spacer(minLength: 12); Group { if let imageName = imageName { articleThumbnail(imageName).resizable().scaledToFill() } else { Image(systemName: icon).font(.system(size: 35)).foregroundColor(.white).frame(width: 130, height: 92).background(LinearGradient(gradient: Gradient(colors: [Color(red: 0.22, green: 0.40, blue: 0.34), Color(red: 0.16, green: 0.20, blue: 0.24)]), startPoint: .topLeading, endPoint: .bottomTrailing)) } }.frame(width: 130, height: 92).clipped().cornerRadius(17) }.padding(18).frame(maxWidth: .infinity, alignment: .leading).background(panel).cornerRadius(25) }.buttonStyle(PlainButtonStyle()) }
}

#if os(iOS)
struct WebPage: UIViewRepresentable {
    @ObservedObject var model: BrowserModel; let tab: BrowserTab; let profileID: UUID
    func makeUIView(context: Context) -> WKWebView { let config = WKWebViewConfiguration(); config.websiteDataStore = dataStore(); let view = WKWebView(frame: .zero, configuration: config); view.navigationDelegate = context.coordinator; model.activeWebView = view; return view }
    func updateUIView(_ view: WKWebView, context: Context) { model.activeWebView = view; if view.url?.absoluteString != tab.url, let url = URL(string: tab.url), !tab.url.isEmpty { view.load(URLRequest(url: url)) } }
    func makeCoordinator() -> Coordinator { Coordinator(model) }
    private func dataStore() -> WKWebsiteDataStore { if tab.isPrivate { return .nonPersistent() }; do { if #available(iOS 17.2, *) { return try WKWebsiteDataStore(forIdentifier: profileID) } }; return .nonPersistent() }
    final class Coordinator: NSObject, WKNavigationDelegate, WKDownloadDelegate {
        let model: BrowserModel; init(_ model: BrowserModel) { self.model = model }
        func webView(_ webView: WKWebView, didStartProvisionalNavigation navigation: WKNavigation!) { DispatchQueue.main.async { [weak self] in self?.model.navigationDidStart() } }
        func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) { let currentURL = webView.url?.absoluteString; let title = webView.title; DispatchQueue.main.async { [weak self] in guard let self = self else { return }; if let currentURL = currentURL { self.model.updateSelected { $0.url = currentURL; $0.title = title ?? currentURL } }; self.model.navigationDidFinish() } }
        func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) { DispatchQueue.main.async { [weak self] in self?.model.navigationDidFail() } }
        func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) { DispatchQueue.main.async { [weak self] in self?.model.navigationDidFail() } }
        func webView(_ webView: WKWebView, didReceive challenge: URLAuthenticationChallenge, completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) { congoTrust(challenge, completionHandler) }
        func webView(_ webView: WKWebView, navigationResponse: WKNavigationResponse, didBecome download: WKDownload) { download.delegate = self }
        func webView(_ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) { download.delegate = self }
        func download(_ download: WKDownload, decideDestinationUsing response: URLResponse, suggestedFilename: String, completionHandler: @escaping (URL?) -> Void) { let base = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0].appendingPathComponent("CongoNet Downloads", isDirectory: true); try? FileManager.default.createDirectory(at: base, withIntermediateDirectories: true); completionHandler(base.appendingPathComponent(suggestedFilename)) }
        func download(_ download: WKDownload, didFailWithError error: Error, resumeData: Data?) { DispatchQueue.main.async { [weak self] in self?.model.error = "Le téléchargement a échoué." } }
        func downloadDidFinish(_ download: WKDownload) { DispatchQueue.main.async { [weak self] in self?.model.recordDownload("Téléchargement terminé") } }
    }
}
#else
struct WebPage: NSViewRepresentable {
    @ObservedObject var model: BrowserModel; let tab: BrowserTab; let profileID: UUID
    func makeNSView(context: Context) -> WKWebView { let config = WKWebViewConfiguration(); config.websiteDataStore = dataStore(); let view = WKWebView(frame: .zero, configuration: config); view.navigationDelegate = context.coordinator; model.activeWebView = view; return view }
    func updateNSView(_ view: WKWebView, context: Context) { model.activeWebView = view; if view.url?.absoluteString != tab.url, let url = URL(string: tab.url), !tab.url.isEmpty { view.load(URLRequest(url: url)) } }
    func makeCoordinator() -> Coordinator { Coordinator(model) }
    private func dataStore() -> WKWebsiteDataStore {
        if tab.isPrivate { return .nonPersistent() }
#if compiler(>=5.9)
        if #available(macOS 14.2, *), let isolated = try? WKWebsiteDataStore(forIdentifier: profileID) { return isolated }
#endif
        return WKWebsiteDataStore.default()
    }
    final class Coordinator: NSObject, WKNavigationDelegate, WKDownloadDelegate {
        let model: BrowserModel; init(_ model: BrowserModel) { self.model = model }
        func webView(_ webView: WKWebView, didStartProvisionalNavigation navigation: WKNavigation!) { DispatchQueue.main.async { [weak self] in self?.model.navigationDidStart() } }
        func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) { let currentURL = webView.url?.absoluteString; let title = webView.title; DispatchQueue.main.async { [weak self] in guard let self = self else { return }; if let currentURL = currentURL { self.model.updateSelected { $0.url = currentURL; $0.title = title ?? currentURL } }; self.model.navigationDidFinish() } }
        func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) { DispatchQueue.main.async { [weak self] in self?.model.navigationDidFail() } }
        func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) { DispatchQueue.main.async { [weak self] in self?.model.navigationDidFail() } }
        func webView(_ webView: WKWebView, didReceive challenge: URLAuthenticationChallenge, completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) { congoTrust(challenge, completionHandler) }
        func webView(_ webView: WKWebView, navigationResponse: WKNavigationResponse, didBecome download: WKDownload) { download.delegate = self }
        func webView(_ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) { download.delegate = self }
        func download(_ download: WKDownload, decideDestinationUsing response: URLResponse, suggestedFilename: String, completionHandler: @escaping (URL?) -> Void) { let base = FileManager.default.urls(for: .downloadsDirectory, in: .userDomainMask)[0].appendingPathComponent("CongoSearch", isDirectory: true); try? FileManager.default.createDirectory(at: base, withIntermediateDirectories: true); completionHandler(base.appendingPathComponent(suggestedFilename)) }
        func download(_ download: WKDownload, didFailWithError error: Error, resumeData: Data?) { DispatchQueue.main.async { [weak self] in self?.model.error = "Le téléchargement a échoué." } }
        func downloadDidFinish(_ download: WKDownload) { DispatchQueue.main.async { [weak self] in self?.model.recordDownload("Téléchargement terminé") } }
    }
}
#endif

private func congoTrust(_ challenge: URLAuthenticationChallenge, _ completion: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
    guard challenge.protectionSpace.authenticationMethod == NSURLAuthenticationMethodServerTrust, let trust = challenge.protectionSpace.serverTrust,
          let certURL = Bundle.main.url(forResource: "congonet_ca", withExtension: "crt"),
          let data = try? Data(contentsOf: certURL), let root = SecCertificateCreateWithData(nil, data as CFData) else { completion(.performDefaultHandling, nil); return }
    let policy = SecPolicyCreateSSL(true, challenge.protectionSpace.host as CFString)
    guard SecTrustSetPolicies(trust, policy) == errSecSuccess,
          SecTrustSetAnchorCertificates(trust, [root] as CFArray) == errSecSuccess,
          SecTrustSetAnchorCertificatesOnly(trust, false) == errSecSuccess else { completion(.cancelAuthenticationChallenge, nil); return }
    var error: CFError?
    if SecTrustEvaluateWithError(trust, &error) { completion(.useCredential, URLCredential(trust: trust)) }
    else { completion(.cancelAuthenticationChallenge, nil) }
}

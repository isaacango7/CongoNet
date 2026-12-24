using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.Wpf;
using System.Collections.ObjectModel;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;

namespace CongoSearch;

public partial class MainWindow : Window
{
    private sealed class TabState { public string Title { get; set; } = "Nouvel onglet"; public string Url { get; set; } = ""; public WebView2? View { get; set; } public bool IsPrivate { get; set; } public string PrivateFolder { get; set; } = ""; }
    private readonly ObservableCollection<TabState> _tabs = new();
    private readonly string _root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "CongoNet", "Search");
    private string _profile = "Personnel";
    private TabState? Active => Tabs.SelectedItem is TabState tab ? tab : null;
    private string ProfileFolder => Path.Combine(_root, Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(_profile))).ToLowerInvariant());
    public MainWindow() { InitializeComponent(); Tabs.ItemsSource = _tabs; var label = new FrameworkElementFactory(typeof(TextBlock)); label.SetBinding(TextBlock.TextProperty, new System.Windows.Data.Binding("Title")); Tabs.ItemTemplate = new DataTemplate { VisualTree = label }; Directory.CreateDirectory(_root); Closed += (_, _) => { foreach (var tab in _tabs.Where(t => t.IsPrivate)) { tab.View?.Dispose(); try { Directory.Delete(tab.PrivateFolder, true); } catch { } } }; var restored = ReadList("tabs"); if (restored.Count == 0) AddTab(); else foreach (var url in restored) AddTab(url); }
    private async void AddTab(string url = "", bool privateMode = false) { var state = new TabState { Url = url, IsPrivate = privateMode, PrivateFolder = privateMode ? Path.Combine(Path.GetTempPath(), "congosearch-private-" + Guid.NewGuid().ToString("N")) : "" }; _tabs.Add(state); Tabs.SelectedItem = state; var view = new WebView2(); state.View = view; BrowserHost.Content = view; var dataFolder = privateMode ? state.PrivateFolder : Path.Combine(ProfileFolder, "webview2"); var env = await CoreWebView2Environment.CreateAsync(null, dataFolder); await view.EnsureCoreWebView2Async(env); view.CoreWebView2.Settings.AreDevToolsEnabled = false; view.CoreWebView2.Settings.IsStatusBarEnabled = false; view.CoreWebView2.NavigationStarting += (_, e) => { if (Active == state) { Address.Text = e.Uri; StatusText.Text = privateMode ? "Navigation privée" : "Chargement sécurisé…"; } }; view.CoreWebView2.NavigationCompleted += (_, _) => { state.Url = view.Source?.ToString() ?? ""; state.Title = string.IsNullOrWhiteSpace(view.CoreWebView2.DocumentTitle) ? state.Url : view.CoreWebView2.DocumentTitle; if (!privateMode) { SaveHistory(state.Url); SaveTabs(); } if (Active == state) { Address.Text = state.Url; StatusText.Text = privateMode ? "Navigation privée" : "Connecté via CongoNet"; } Tabs.Items.Refresh(); }; view.CoreWebView2.DownloadStarting += (_, e) => { if (privateMode) { e.Cancel = true; StatusText.Text = "Téléchargements désactivés en navigation privée"; return; } var folder = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), "Downloads"); Directory.CreateDirectory(folder); var path = Path.Combine(folder, Path.GetFileName(e.ResultFilePath)); e.ResultFilePath = path; SaveList("downloads", Path.GetFileName(path)); StatusText.Text = "Téléchargement : " + Path.GetFileName(path); }; if (!string.IsNullOrWhiteSpace(url)) view.Source = new Uri(url); else ShowNewTab(); }
    private void ShowNewTab() { BrowserHost.Content = new Border { Background = System.Windows.Media.Brushes.White, Child = new TextBlock { Text = "Explorez CongoNet.", FontSize = 34, HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center, Foreground = System.Windows.Media.Brushes.Black } }; }
    private async void Navigate(string input) { var text = input.Trim(); if (text.Length == 0) return; var target = text.Contains(' ') || !text.Contains('.') && !text.StartsWith("http", StringComparison.OrdinalIgnoreCase) ? "https://congo.cd/search?q=" + Uri.EscapeDataString(text) : text.Contains("://") ? text : "https://" + text; if (!Uri.TryCreate(target, UriKind.Absolute, out var uri) || uri.Scheme is not ("http" or "https")) { StatusText.Text = "Adresse invalide"; return; } if (Active?.View is { } view) view.Source = uri; else AddTab(uri.ToString()); await Task.CompletedTask; }
    private void NewTab_Click(object sender, RoutedEventArgs e) => AddTab();
    private void CloseTab_Click(object sender, RoutedEventArgs e) { if (Active is not { } tab) return; _tabs.Remove(tab); tab.View?.Dispose(); if (!string.IsNullOrEmpty(tab.PrivateFolder)) try { Directory.Delete(tab.PrivateFolder, true); } catch { } SaveTabs(); if (_tabs.Count == 0) AddTab(); }
    private void Address_KeyDown(object sender, KeyEventArgs e) { if (e.Key == Key.Enter) Navigate(Address.Text); }
    private void Back_Click(object sender, RoutedEventArgs e) { if (Active?.View?.CanGoBack == true) Active.View.GoBack(); }
    private void Forward_Click(object sender, RoutedEventArgs e) { if (Active?.View?.CanGoForward == true) Active.View.GoForward(); }
    private void Reload_Click(object sender, RoutedEventArgs e) => Active?.View?.Reload();
    private void Tabs_SelectionChanged(object sender, SelectionChangedEventArgs e) { if (Active is { } tab) { BrowserHost.Content = tab.View; Address.Text = tab.Url; ProfileButton.Content = _profile + " ▾"; } }
    private void Profile_Click(object sender, RoutedEventArgs e) { var menu = new ContextMenu(); var names = new[] { "Personnel" }.Concat(ReadProfiles().Where(n => n != "Personnel")).Distinct().Take(10).ToList(); foreach (var name in names) { var item = new MenuItem { Header = name + (_profile == name ? "  ✓" : "") }; item.Click += (_, _) => SwitchProfile(name); menu.Items.Add(item); } menu.Items.Add(new Separator()); var add = new MenuItem { Header = "Nouveau profil isolé…", IsEnabled = names.Count < 10 }; add.Click += (_, _) => { var name = Microsoft.VisualBasic.Interaction.InputBox("Nom du nouveau profil", "CongoSearch", "Profil").Trim(); if (name.Length > 0 && name.Length < 41) { var list = ReadProfiles(); if (!list.Contains(name) && name != "Personnel" && list.Count < 9) { list.Add(name); WriteProfiles(list); SwitchProfile(name); } } }; menu.Items.Add(add); menu.IsOpen = true; }
    private void SwitchProfile(string name) { SaveTabs(); foreach (var tab in _tabs.ToArray()) { tab.View?.Dispose(); _tabs.Remove(tab); } _profile = name; ProfileButton.Content = name + " ▾"; var restored = ReadList("tabs"); if (restored.Count == 0) AddTab(); else foreach (var url in restored) AddTab(url); }
    private void Menu_Click(object sender, RoutedEventArgs e) { var menu = new ContextMenu(); menu.Items.Add(new MenuItem { Header = "Nouvel onglet privé", Command = new RelayCommand(() => AddTab(privateMode: true)) }); AddPanelItem(menu, "Historique", "history"); AddPanelItem(menu, "Favoris", "bookmarks"); AddPanelItem(menu, "Téléchargements", "downloads"); menu.IsOpen = true; }
    private void AddPanelItem(ContextMenu menu, string title, string kind) { var item = new MenuItem { Header = title }; item.Click += (_, _) => ShowList(kind); menu.Items.Add(item); }
    private void ShowList(string kind) { var values = ReadList(kind); var list = new ListBox { ItemsSource = values, Padding = new Thickness(18), FontSize = 14 }; list.MouseDoubleClick += (_, _) => { if (list.SelectedItem is string text && kind != "downloads") Navigate(text); }; BrowserHost.Content = list; }
    private void Bookmark_Click(object sender, RoutedEventArgs e) { if (Active is not { Url.Length: > 0 } tab) return; SaveList("bookmarks", tab.Url); StatusText.Text = "Favori ajouté à ce profil"; }
    private void SaveHistory(string url) { if (string.IsNullOrWhiteSpace(url) || !url.StartsWith("http", StringComparison.Ordinal)) return; SaveList("history", url); }
    private void SaveList(string kind, string value) { var items = ReadList(kind); items.Remove(value); items.Insert(0, value); WriteList(kind, items.Take(500).ToList()); }
    private List<string> ReadList(string kind) { var path = Path.Combine(ProfileFolder, kind + ".json"); return File.Exists(path) ? JsonSerializer.Deserialize<List<string>>(File.ReadAllText(path)) ?? new() : new(); }
    private void WriteList(string kind, List<string> values) { Directory.CreateDirectory(ProfileFolder); File.WriteAllText(Path.Combine(ProfileFolder, kind + ".json"), JsonSerializer.Serialize(values)); }
    private List<string> ReadProfiles() { var path = Path.Combine(_root, "profiles.json"); return File.Exists(path) ? JsonSerializer.Deserialize<List<string>>(File.ReadAllText(path)) ?? new() : new(); }
    private void WriteProfiles(List<string> values) => File.WriteAllText(Path.Combine(_root, "profiles.json"), JsonSerializer.Serialize(values));
    private void SaveTabs() => WriteList("tabs", _tabs.Where(t => !t.IsPrivate && t.Url.StartsWith("http", StringComparison.Ordinal)).Select(t => t.Url).Take(50).ToList());
}

internal sealed class RelayCommand(Action action) : ICommand { public event EventHandler? CanExecuteChanged; public bool CanExecute(object? parameter) => true; public void Execute(object? parameter) => action(); }

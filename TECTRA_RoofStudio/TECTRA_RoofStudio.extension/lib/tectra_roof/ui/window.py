"""WPF bindings, invoked exclusively by a modal pyRevit command."""
import os, sys, json, io
from tectra_roof.ui.application import Studio, SettingsStore, NAV, PRODUCT_VERSION
from tectra_roof.ui.host import ReadSession
from tectra_roof.ui.errors import record, export_report
from tectra_roof.core.version import CORE_VERSION

def launch(page,uiapp):
    from pyrevit import forms, HOST_APP
    from System.Windows import Visibility, Clipboard, MessageBox
    from System import Environment, Object
    from System.Windows.Controls import ListBoxItem, TextBlock, Border, StackPanel
    from System.Windows import Thickness, TextWrapping
    from Microsoft.Win32 import SaveFileDialog
    extension=os.path.abspath(os.path.join(os.path.dirname(__file__),'..','..','..'))
    local=os.environ.get('LOCALAPPDATA')
    if not local: raise RuntimeError('LOCALAPPDATA unavailable; settings path cannot be safely determined')
    session=ReadSession(uiapp,True,lambda a,b:Object.ReferenceEquals(a,b))
    host=session.snapshot()
    host['python_engine']=sys.version.splitlines()[0]
    host['dotnet']=str(Environment.Version)
    try:
        from pyrevit.versionmgr import get_pyrevit_version
        host['pyrevit_version']=str(get_pyrevit_version())
    except Exception: host['pyrevit_version']='unavailable'
    host['extension_directory']=extension
    store=SettingsStore(os.path.join(local,'TECTRA','RoofStudio','settings.json'))
    studio=Studio(extension,store,host)
    class StudioWindow(forms.WPFWindow):
        def __init__(self):
            forms.WPFWindow.__init__(self,os.path.join(extension,'resources','ui','Studio.xaml'))
            self.report=''; self.report_data={}; self.VersionLabel.Text='v'+PRODUCT_VERSION+' / Core '+CORE_VERSION
            self.keys=[]
            groups={'dashboard':'DESIGN','truss':'STRUCTURE','assembly':'CONSTRUCTION','system':'MANAGEMENT'}
            for key,label in NAV:
                if key in groups:
                    header=ListBoxItem(); header.Content=groups[key]; header.IsEnabled=False; header.FontSize=11
                    self.Navigation.Items.Add(header); self.keys.append(None)
                active=key in ('dashboard','system','settings','diagnostics')
                item=ListBoxItem(); itemText=TextBlock(); itemText.Text=(u'\u25c6  ' if active else u'\u25c7  ')+label+(u'  [planned]' if not active else ''); itemText.TextWrapping=TextWrapping.Wrap; item.Content=itemText
                item.ToolTip='Available workspace' if active else 'Future module; no generation enabled'
                self.Navigation.Items.Add(item); self.keys.append(key)
            self.Navigation.SelectionChanged+=self.changed
            self.CloseButton.Click+=lambda s,e:self.Close()
            self.SystemButton.Click+=lambda s,e:self.select('system')
            self.DiagButton.Click+=lambda s,e:self.select('diagnostics')
            self.SettingsButton.Click+=lambda s,e:self.select('settings')
            self.CopyButton.Click+=self.copy_report; self.ExportButton.Click+=self.export_report
            self.SaveButton.Click+=self.save_settings; self.ResetButton.Click+=self.reset_settings
            for box,values in ((self.UnitsBox,['m','cm','mm']),(self.ThemeBox,['dark']),(self.PresetBox,['famagusta']),(self.DiagnosticBox,['standard','minimal'])):
                for value in values: box.Items.Add(value)
            self.select(page)
        def log_error(self,command,error):
            try: record(command,error,os.path.dirname(store.path))
            except Exception: self.StatusLabel.Text='Local error log unavailable.'
        def row(self,panel,title,value,warning=False):
            card=Border(); card.Style=self.FindResource('RecordCard'); content=StackPanel()
            caption=TextBlock(); caption.Style=self.FindResource('SectionTitle'); caption.Text=title; caption.Margin=Thickness(0,0,0,4)
            body=TextBlock(); body.Text=value; body.TextWrapping=TextWrapping.Wrap
            if warning: body.Style=self.FindResource('StatusWarning')
            content.Children.Add(caption); content.Children.Add(body); card.Child=content; panel.Children.Add(card)
        def render_report(self,key,data):
            self.StructuredRows.Children.Clear()
            if key=='system':
                for module in data['modules']:
                    self.row(self.StructuredRows,module['id']+' / '+module['name'], 'Version '+module['version']+' | '+module['status'].upper()+' | '+module['availability']+'\nCompatibility: '+module['compatibility']+'\nDependencies: '+(', '.join(module['dependencies']) or 'None'))
                return
            self.row(self.StructuredRows,'APPLICATION ENVIRONMENT','Product '+data['application_version']+' / Core '+data['core_version'])
            self.row(self.StructuredRows,'HOST / EXECUTION','\n'.join(k+': '+str(v) for k,v in sorted(data['host'].items())))
            self.row(self.StructuredRows,'CONFIGURATION',data['configuration'],data['configuration']!='valid')
            self.row(self.StructuredRows,'INSTALLATION',data['installation']['status'].upper()+' | '+data['installation']['identity']+' | '+data['installation']['version'],data['installation']['status']!='verified')
            self.row(self.StructuredRows,'RECENT DEPLOYMENT OPERATIONS','\n'.join(e['timestamp']+' | '+e['mode']+' | '+e['status'] for e in data['installation']['recent_operations']) or 'No recognized local deployment history.')
            self.row(self.StructuredRows,'INSTALLER PREFLIGHT',data['compatibility']['installer_evidence']['status'].upper()+' | '+str(len(data['compatibility']['installer_evidence'].get('fixture_results',[])))+' fixture records')
            self.row(self.StructuredRows,'RESOURCES','\n'.join(k+' : '+v['status'].upper() for k,v in sorted(data['resource_details'].items())),not all(data['resources'].values()))
            self.row(self.StructuredRows,'MODULE STATUS','\n'.join(m['id']+' | '+m['name']+' | '+m['availability'] for m in data['modules']))
            self.row(self.StructuredRows,'RECENT ERRORS','\n'.join(e.get('timestamp','')+' | '+e.get('exception_type','Unknown')+' | '+e.get('operation','') for e in data['recent_errors']) or 'No recorded errors in selected report scope.')
            self.row(self.StructuredRows,'COMPATIBILITY / WARNINGS',data['runtime_verification']+'\n'+'\n'.join(data['warnings']),True)
        def select(self,key): self.Navigation.SelectedIndex=self.keys.index(key)
        def changed(self,s,e):
            i=self.Navigation.SelectedIndex
            if i<0: return
            key=self.keys[i]
            if key is None: return
            self.report=''; self.report_data={}
            label=dict(NAV)[key]; self.PageTitle.Text=label
            self.DashboardRows.Children.Clear()
            self.ReportCard.Visibility=Visibility.Collapsed; self.SettingsCard.Visibility=Visibility.Collapsed; self.QuickActions.Visibility=Visibility.Collapsed
            try:
                host.pop('document_title',None); host.update(session.snapshot()); studio.host=host.copy()
                data=studio.route(key)
                self.Subtitle.Text='Phase 01 / compatibility checkpoint'
                if key=='dashboard':
                    self.SummaryTitle.Text='System overview'
                    self.SummaryText.Text='Read-only workspace | No geometry or structural generation enabled.'
                    health=studio.report()
                    self.row(self.DashboardRows,'ACTIVE DOCUMENT',host.get('document_title',host['project']))
                    self.row(self.DashboardRows,'REVIT ENVIRONMENT',host['revit_version']+' | pyRevit '+host.get('pyrevit_version','unavailable'))
                    self.row(self.DashboardRows,'SYSTEM READINESS','Resource integrity: '+health['installation']['status']+' | Settings: '+health['configuration'],health['installation']['status']!='verified')
                    self.row(self.DashboardRows,'MODULE AVAILABILITY',str(data['planned'])+' planned feature modules | Preset: '+data['preset'])
                    self.row(self.DashboardRows,'RUNTIME STATUS','Not tested in Revit. '+str(len(health['recent_errors']))+' recent logged errors.',True)
                    self.QuickActions.Visibility=Visibility.Visible
                elif key in ('system','diagnostics'):
                    self.SummaryTitle.Text='Actual registry and environment'; self.SummaryText.Text='Core '+data['core_version']+' | Application '+data['application_version']+'\nNo structural results are claimed.'
                    self.report_data=data; self.report=json.dumps(data,indent=2,ensure_ascii=True); self.ReportText.Text=self.report; self.render_report(key,data); self.ReportCard.Visibility=Visibility.Visible
                elif key=='settings':
                    self.SummaryTitle.Text='Local preferences'; self.SummaryText.Text='Stored outside the extension. The Famagusta preset is not engineering verified.'
                    self.populate(data['settings']); self.SettingsMessage.Text=''; self.SettingsCard.Visibility=Visibility.Visible
                else:
                    self.SummaryTitle.Text='Planned workspace'; self.SummaryText.Text=data['message']
                if key in ('dashboard','system','settings','diagnostics'):
                    studio.observe_workspace(key)
                    if key in ('system','diagnostics'):
                        self.report_data=studio.report(); self.report=json.dumps(self.report_data,indent=2,ensure_ascii=True); self.ReportText.Text=self.report
            except Exception as error:
                self.report=''; self.report_data={}; self.ReportText.Text=''
                self.log_error(key,error)
                self.SummaryTitle.Text='Workspace unavailable'; self.SummaryText.Text='Unable to load this workspace. Check installation resources or reset invalid settings.'
                if key=='settings': self.SettingsCard.Visibility=Visibility.Visible; self.SettingsMessage.Text='Settings load failed. Reset explicitly to replace invalid settings.'
        def populate(self,d):
            for box,k in ((self.UnitsBox,'units'),(self.ThemeBox,'theme'),(self.PresetBox,'preset'),(self.DiagnosticBox,'diagnostics')): box.SelectedItem=d[k]
        def save_settings(self,s,e):
            try:
                store.save({'schema_version':1,'units':str(self.UnitsBox.SelectedItem),'theme':str(self.ThemeBox.SelectedItem),'preset':str(self.PresetBox.SelectedItem),'diagnostics':str(self.DiagnosticBox.SelectedItem)})
                self.SettingsMessage.Text='Preferences saved locally.'
            except Exception as error: self.log_error('settings.save',error); self.SettingsMessage.Text='Save failed. Existing preferences retained.'
        def reset_settings(self,s,e):
            from System.Windows import MessageBoxButton, MessageBoxResult
            if MessageBox.Show('Replace local preferences with defaults?','TECTRA',MessageBoxButton.YesNo)!=MessageBoxResult.Yes: return
            try: self.populate(store.reset()); self.SettingsMessage.Text='Defaults restored.'
            except Exception as error: self.log_error('settings.reset',error); self.SettingsMessage.Text='Reset failed.'
        def copy_report(self,s,e):
            if not self.report_data: self.StatusLabel.Text='No current report to copy.'; return
            try: Clipboard.SetText(self.report); self.StatusLabel.Text='Report copied.'
            except Exception as error: self.log_error('diagnostics.copy',error); self.StatusLabel.Text='Clipboard unavailable.'
        def export_report(self,s,e):
            if not self.report_data: self.StatusLabel.Text='No current report to export.'; return
            try:
                dlg=SaveFileDialog(); dlg.Filter='JSON report (*.json)|*.json'; dlg.FileName='TECTRA-diagnostics.json'
                if dlg.ShowDialog()!=True: return
                export_report(dlg.FileName,self.report_data)
                self.StatusLabel.Text='Report exported locally.'
            except Exception as error: self.log_error('diagnostics.export',error); self.StatusLabel.Text='Export failed.'
    try: StudioWindow().show_dialog()
    finally: session.close()

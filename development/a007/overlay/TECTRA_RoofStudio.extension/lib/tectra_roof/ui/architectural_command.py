"""Modal Revit command for the first A007 vertical slice. Preview is read-only."""
from __future__ import division
import os
import json
import math
import threading
from tectra_roof.contracts.geometry import Point, difference
from tectra_roof.modules.roof_design import fillet, validate_patches
from tectra_roof.modules.design_plan import DesignPlan, parse_patches, parse_supports, chain_lines, native_slope_edge
from tectra_roof.adapters.architectural_writer import RevitWriter, from_xyz, patch_from_face, roof_vertical_thickness, _same_points
from tectra_roof.core.model_operation import OperationGuard, safe_rollback_observed
from tectra_roof.modules.quantity_preview import quantities
from tectra_roof.modules.input_controls import apply_elevations, layout_metrics, require_overhang_ack
from tectra_roof.modules.connection_joint import joint_catalog, select_joint
from tectra_roof.modules.connection_library import TEMPLATES, template_members
from tectra_roof.modules.supplemental import parse_bays
from tectra_roof.modules.roof_assembly import parse_layer_rows, FUNCTIONS
from tectra_roof.modules.system_lifecycle import schedule_csv
from tectra_roof.modules.independent_beams import parse_beams, ROLES

XAML=r'''<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
 xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml" Title="TECTRA | Roof and truss designer"
 Width="1160" Height="820" MinWidth="820" MinHeight="620" WindowStartupLocation="CenterOwner" Background="#F4F6F9">
 <Grid Margin="18">
  <Grid.RowDefinitions><RowDefinition Height="Auto"/><RowDefinition Height="*"/><RowDefinition Height="Auto"/></Grid.RowDefinitions>
  <StackPanel Margin="0,0,0,14">
   <TextBlock Text="TECTRA ROOF STUDIO" FontSize="26" FontWeight="SemiBold" Foreground="#173655"/>
   <TextBlock Text="Architectural surface / adaptive primary framing" FontSize="15" Foreground="#46627B"/>
   <TextBlock Text="Revit internal XYZ in metres (not survey coordinates). Framing is geometric, not engineered or load-checked." TextWrapping="Wrap" Foreground="#7C4321"/>
  </StackPanel>
  <Grid Grid.Row="1">
   <Grid.ColumnDefinitions><ColumnDefinition Width="*"/><ColumnDefinition Width="*"/></Grid.ColumnDefinitions>
   <ScrollViewer Grid.Column="0" VerticalScrollBarVisibility="Auto" Margin="0,0,12,0">
    <StackPanel Background="White" Margin="0,0,4,0">
     <TextBlock Text="01  ROOF INPUT" FontWeight="Bold" Margin="8"/>
     <TextBlock Margin="8,0" Text="Mode"/><ComboBox x:Name="Mode" Margin="8"/>
     <TextBlock Margin="8,0" Text="Boundary: X,Y,Z per line; blank line separates patches." TextWrapping="Wrap"/>
     <TextBox x:Name="Vertices" Margin="8" Height="128" AcceptsReturn="True" VerticalScrollBarVisibility="Auto" FontFamily="Consolas"/>
     <TextBlock Margin="8,0" Text="Optional slope: patch, base Z (m), signed pitch (%), direction (degrees from +X). Base is at minimum projected coordinate." TextWrapping="Wrap"/>
     <TextBox x:Name="SlopeRows" Margin="8" Height="56" AcceptsReturn="True" VerticalScrollBarVisibility="Auto" FontFamily="Consolas"/>
     <TextBlock Margin="8,0" Text="Optional edge elevations (override slope): patch, edge, start Z, end Z (m); indices before fillets." TextWrapping="Wrap"/>
     <TextBox x:Name="EdgeRows" Margin="8" Height="56" AcceptsReturn="True" VerticalScrollBarVisibility="Auto" FontFamily="Consolas"/>
     <TextBlock Margin="8,0" Text="Optional fillets: patch,corner,radius,segments (1-based; planar convex only)." TextWrapping="Wrap"/>
     <TextBox x:Name="Fillets" Margin="8" Height="56" AcceptsReturn="True" VerticalScrollBarVisibility="Auto" FontFamily="Consolas"/>
     <TextBlock Margin="8,0" Text="Roof representation"/><ComboBox x:Name="Representation" Margin="8"/>
     <TextBlock Margin="8,0" Text="Native roof type (for footprint mode)"/><ComboBox x:Name="RoofType" Margin="8"/>
     <TextBlock Margin="8,0" x:Name="TypeHint" TextWrapping="Wrap" Foreground="#46627B"/>
     <TextBlock Margin="8,0" Text="Vertical roof thickness (m); must match native type"/><TextBox x:Name="ThicknessValue" Margin="8" Text="0.20"/>
     <TextBlock Margin="8,0" Text="Geometric solid material"/><ComboBox x:Name="Material" Margin="8"/>
     <TextBlock Margin="8,0" Text="Optional geometric assembly, top to bottom: name; function; material number; vertical thickness (m). Total must match roof thickness." TextWrapping="Wrap"/>
     <TextBlock Margin="8,0" Text="Functions: covering, insulation, air_control, vapour_control, liner, deck, other" TextWrapping="Wrap"/>
     <TextBox x:Name="AssemblyRows" Margin="8" Height="80" AcceptsReturn="True"/>
     <TextBlock Margin="8,0" Text="Material numbers (actual loaded project materials)"/>
     <ComboBox x:Name="AssemblyMaterials" Margin="8"/>
     <TextBlock Margin="8,0" Text="Reference level"/><ComboBox x:Name="Level" Margin="8"/>
     <TextBlock Text="02  PRIMARY STRUCTURE" FontWeight="Bold" Margin="8,16,8,8"/>
     <TextBlock Margin="8,0" Text="Two intended support centerlines per patch: patch; X,Y,Z; X,Y,Z. Z = required bottom-chord bearing centerline." TextWrapping="Wrap"/>
     <TextBox x:Name="Supports" Margin="8" Height="90" AcceptsReturn="True" VerticalScrollBarVisibility="Auto" FontFamily="Consolas"/>
     <CheckBox x:Name="SupportConfirm" Margin="8" Content="I confirm the intended support geometry and elevations."/>
     <CheckBox x:Name="OverhangConfirm" Margin="8"><TextBlock Text="I acknowledge unmodeled roof overhangs; no cantilever or bearing design is included." TextWrapping="Wrap"/></CheckBox>
     <TextBlock Margin="8,0" Text="Frame direction (degrees from project X)"/><TextBox x:Name="Angle" Margin="8" Text="0"/>
     <TextBlock Margin="8,0" Text="Maximum target frame spacing (m)"/><TextBox x:Name="Spacing" Margin="8" Text="8"/>
     <TextBlock Margin="8,0" Text="Panels per frame"/><TextBox x:Name="Panels" Margin="8" Text="6"/>
     <TextBlock Margin="8,0" Text="Top-chord centerline clearance below roof underside (m)" TextWrapping="Wrap"/><TextBox x:Name="Clearance" Margin="8" Text="0.15"/>
     <TextBlock Margin="8,0" Text="Minimum bottom-chord centerline Z (m), not physical clear headroom" TextWrapping="Wrap"/><TextBox x:Name="BottomMin" Margin="8" Text="0"/>
     <TextBlock Margin="8,0" Text="Minimum geometric truss depth (m)"/><TextBox x:Name="DepthMin" Margin="8" Text="0.40"/>
     <TextBlock Margin="8,0" Text="Member cross-section rotation (degrees, native beam parameter)"/><TextBox x:Name="SectionRotation" Margin="8" Text="0"/>
     <TextBlock Margin="8,0" Text="Optional minimum actual framing profile Z (m), blank = no lower bound" TextWrapping="Wrap"/><TextBox x:Name="PhysicalMinZ" Margin="8"/>
     <TextBlock Margin="8,0" Text="Truss pattern"/><ComboBox x:Name="Pattern" Margin="8"/>
     <TextBlock Margin="8,0" Text="Loaded family type: top chord"/><ComboBox x:Name="TopType" Margin="8"/>
     <TextBlock Margin="8,0" Text="Loaded family type: bottom chord"/><ComboBox x:Name="BottomType" Margin="8"/>
     <TextBlock Margin="8,0" Text="Loaded family type: verticals"/><ComboBox x:Name="VerticalType" Margin="8"/>
     <TextBlock Margin="8,0" Text="Loaded family type: diagonals"/><ComboBox x:Name="DiagonalType" Margin="8"/>
     <CheckBox x:Name="ColumnsEnabled" Margin="8" Content="Explicitly generate vertical columns at every intended bearing node"/>
     <TextBlock Margin="8,0" Text="Column base Z (m)"/><TextBox x:Name="ColumnBase" Margin="8" Text="0"/>
     <TextBlock Margin="8,0" Text="Loaded structural column family type"/><ComboBox x:Name="ColumnType" Margin="8"/>
     <TextBlock Text="03  SECONDARY &amp; CLERESTORY" FontWeight="Bold" Margin="8,16,8,8"/>
     <CheckBox x:Name="PurlinEnabled" Margin="8" Content="Create secondary purlins between supported frames"/>
     <TextBlock Margin="8,0" Text="Maximum purlin plan spacing (m)"/><TextBox x:Name="PurlinSpacing" Margin="8" Text="1.50"/>
     <TextBlock Margin="8,0" Text="Purlin centerline rise above top chord (m)"/><TextBox x:Name="PurlinRise" Margin="8" Text="0.05"/>
     <TextBlock Margin="8,0" Text="Loaded purlin family type"/><ComboBox x:Name="PurlinType" Margin="8"/>
     <TextBlock Margin="8,0" Text="Optional vertical clerestory: patch,edge,patch,edge (1-based, coincident plan edges after fillets)." TextWrapping="Wrap"/>
     <TextBox x:Name="ClerestoryEdges" Margin="8" Height="56" AcceptsReturn="True" VerticalScrollBarVisibility="Auto"/>
     <TextBlock Margin="8,0" Text="Geometric clerestory panel thickness (m)"/><TextBox x:Name="PanelThickness" Margin="8" Text="0.024"/>
     <TextBlock Margin="8,0" Text="Panel top/bottom gap clearance (m)"/><TextBox x:Name="PanelClearance" Margin="8" Text="0.05"/>
     <TextBlock Margin="8,0" Text="Clerestory panel material (concept only)"/><ComboBox x:Name="PanelMaterial" Margin="8"/>
     <CheckBox x:Name="EdgeTies" Margin="8" Content="Add longitudinal edge ties between actual truss end nodes"/>
     <TextBlock Margin="8,0" Text="Bracing rows: patch; roof/vertical/bottom; bay numbers (1-based, comma-separated)" TextWrapping="Wrap"/>
     <TextBox x:Name="BracingBays" Margin="8" Height="56" AcceptsReturn="True"/>
     <TextBlock Margin="8,0" Text="Loaded framing type for supplemental ties/braces"/><ComboBox x:Name="SupplementalType" Margin="8"/>
     <TextBlock Text="04  OPTIONAL NATIVE JOINT" FontWeight="Bold" Margin="8,16,8,8"/>
     <TextBlock Margin="8,0" Text="One native detailed connection: patch, frame, joint number (1-based); blank = no connection." TextWrapping="Wrap"/>
     <TextBox x:Name="ConnectionJoint" Margin="8"/>
     <TextBlock Margin="8,0" Text="Connection template (unsupported templates are explicitly refused)" TextWrapping="Wrap"/>
     <ComboBox x:Name="ConnectionTemplate" Margin="8"/>
     <TextBlock Margin="8,0" Text="Loaded detailed Revit connection type (must match the selected actual joint)" TextWrapping="Wrap"/>
     <ComboBox x:Name="ConnectionType" Margin="8"/>
    </StackPanel>
   </ScrollViewer>
   <ScrollViewer Grid.Column="1" VerticalScrollBarVisibility="Auto" HorizontalScrollBarVisibility="Auto">
    <StackPanel Background="White" Margin="4,0,0,0">
     <TextBlock Text="05  VALIDATION &amp; PREVIEW" FontWeight="Bold" Margin="12"/>
     <TextBlock Text="Plan: roof outline / green supports / blue frames" Margin="12,0"/>
     <Canvas x:Name="PlanCanvas" Width="480" Height="270" Background="#EAF0F5" Margin="12"/>
     <TextBlock Text="First frame section: member centerlines" Margin="12,0"/>
     <Canvas x:Name="SectionCanvas" Width="480" Height="220" Background="#EAF0F5" Margin="12"/>
     <TextBlock x:Name="Summary" Margin="12" TextWrapping="Wrap" Text="Enter inputs, then validate. No model changes occur during preview."/>
     <TextBlock Margin="12" TextWrapping="Wrap" Foreground="#7C4321" Text="Native footprint mode supports one planar low edge or flat roof. Geometric solid mode is a Generic Model DirectShape, not a native roof: limited hosting, scheduling and editing. Segmented surfaces may have triangle seams. Optional explicit vertical columns; no verified bearing or load design. One optional native detailed joint; not the complete connection library."/>
    </StackPanel>
   </ScrollViewer>
  </Grid>
  <DockPanel Grid.Row="2" Margin="0,14,0,0">
   <StackPanel DockPanel.Dock="Right" Orientation="Horizontal">
    <Button x:Name="PreviewButton" Content="Validate and preview" Padding="16,9" Margin="4"/>
    <Button x:Name="GenerateButton" Content="Create model elements" Padding="16,9" Margin="4" IsEnabled="False" Background="#CBE1F5"/>
    <Button x:Name="CancelButton" Content="Cancel" Padding="16,9" Margin="4" IsCancel="True"/>
   </StackPanel>
   <TextBlock x:Name="Status" VerticalAlignment="Center" TextWrapping="Wrap" Margin="4" Foreground="#173655"/>
  </DockPanel>
 </Grid>
</Window>'''

def _line_endpoints(db,curve):
    if not isinstance(curve,db.Line): raise ValueError('Only straight model edges are supported by this increment')
    return tuple(from_xyz(curve.GetEndPoint(i)) for i in (0,1))

def _read_model_edges(db,doc,refs):
    rows=[]
    for ref in refs:
        e=doc.GetElement(ref.ElementId)
        if not isinstance(e,db.ModelCurve): raise ValueError('Select model lines only')
        rows.append(_line_endpoints(db,e.GeometryCurve))
    return chain_lines(rows)

def _picked_support(db,doc,ref):
    e=doc.GetElement(ref.ElementId)
    if isinstance(e,db.ModelCurve): return _line_endpoints(db,e.GeometryCurve)
    if isinstance(e,db.FamilyInstance) and e.Category is not None and e.Category.Id.Equals(db.ElementId(db.BuiltInCategory.OST_StructuralFraming)) and isinstance(e.Location,db.LocationCurve):
        return _line_endpoints(db,e.Location.Curve)
    raise ValueError('Select model lines or straight structural framing centerlines')

def _vertices_text(patch):
    return '\n'.join(','.join('%.9f'%v for v in p.xyz()) for p in patch.points)

def _fillets(patches,text):
    commands={}
    for line in text.splitlines():
        if not line.strip(): continue
        row=line.split(',')
        if len(row)!=4: raise ValueError('Fillet rows require patch,corner,radius,segments')
        i,j=int(row[0])-1,int(row[1])-1
        if not 0<=i<len(patches) or not 0<=j<len(patches[i].points): raise ValueError('Fillet patch or corner outside range')
        if (i,j) in commands: raise ValueError('Duplicate fillet corner')
        commands[i,j]=(float(row[2]),int(row[3]))
    out=list(patches)
    for i,j in sorted(commands,reverse=True):
        radius,segments=commands[i,j]; out[i]=fillet(out[i],j,radius,segments)
    return validate_patches(out)

def _element_label(db,e):
    try:
        p=e.get_Parameter(db.BuiltInParameter.SYMBOL_NAME_PARAM); name=p.AsString() if p else None
        if not name: name=db.Element.Name.GetValue(e)
    except Exception: name=str(e.Id)
    family=getattr(e,'FamilyName',None)
    return ('%s : '%family if family else '')+str(name)+' [#'+str(e.Id)+']'

def _fit(points,width,height):
    minx=min(p[0] for p in points); maxx=max(p[0] for p in points)
    miny=min(p[1] for p in points); maxy=max(p[1] for p in points)
    scale=min((width-36)/max(maxx-minx,1e-6),(height-36)/max(maxy-miny,1e-6))
    def project(p):
        return ((p[0]-(minx+maxx)/2.)*scale+width/2.,height/2.-(p[1]-(miny+maxy)/2.)*scale)
    return project

def _preview(plan,canvas,section):
    from System.Windows.Shapes import Line
    from System.Windows.Media import Brushes
    from System.Windows.Controls import TextBlock, Canvas
    canvas.Children.Clear(); section.Children.Clear()
    def draw(target,projection,a,b,brush,width):
        x1,y1=projection(a); x2,y2=projection(b)
        l=Line(); l.X1=x1; l.Y1=y1; l.X2=x2; l.Y2=y2; l.Stroke=brush; l.StrokeThickness=width
        target.Children.Add(l)
    xy=lambda p:(p.x,p.y)
    proj=_fit([p for patch in plan.patches for p in patch.plan],canvas.Width,canvas.Height)
    for index,patch in enumerate(plan.patches):
        for edge,(a,b) in enumerate(zip(patch.plan,patch.plan[1:]+patch.plan[:1])):
            draw(canvas,proj,a,b,Brushes.DarkSlateGray,2)
            x,y=proj(((a[0]+b[0])/2.,(a[1]+b[1])/2.))
            label=TextBlock(); label.Text='%d:%d'%(index+1,edge+1); label.FontSize=10
            label.Foreground=Brushes.DarkSlateGray; label.Background=Brushes.White
            Canvas.SetLeft(label,x+3); Canvas.SetTop(label,y+2); canvas.Children.Add(label)
    for support in plan.supports:
        for a,b in support: draw(canvas,proj,xy(a),xy(b),Brushes.SeaGreen,3)
    all_frames=[f for fs in plan.frames_by_patch for f in fs]
    for f in all_frames: draw(canvas,proj,xy(f.top[0]),xy(f.top[-1]),Brushes.SteelBlue,2)
    for members in plan.secondary_by_patch:
        for entry in members: draw(canvas,proj,xy(entry.member.start),xy(entry.member.end),Brushes.Teal,1.4)
    for panel in plan.panels: draw(canvas,proj,xy(panel.points[0]),xy(panel.points[1]),Brushes.DarkOrange,3)
    if all_frames:
        f=all_frames[0]; a=f.bottom[0]; b=f.bottom[-1]; d=math.hypot(b.x-a.x,b.y-a.y)
        def xz(p): return ((p.x-a.x)*(b.x-a.x)/d+(p.y-a.y)*(b.y-a.y)/d,p.z)
        project=_fit([xz(p) for p in f.top+f.bottom],section.Width,section.Height)
        for m in f.members: draw(section,project,xz(m.start),xz(m.end),Brushes.SteelBlue if m.role in ('top','bottom') else Brushes.DarkSlateGray,2)
        for joint in joint_catalog(f):
            p=Point(*joint['point']); x,y=project(xz(p))
            label=TextBlock(); label.Text='J%d'%(joint['node']+1); label.FontSize=10
            label.Foreground=Brushes.DarkSlateGray; label.Background=Brushes.White
            Canvas.SetLeft(label,x+3); Canvas.SetTop(label,y+2); section.Children.Add(label)
    return all_frames

def show_dialog(uiapp,db,doc,patch=None,existing=False,existing_thickness=None,support_text=''):
    import clr
    clr.AddReference('PresentationFramework'); clr.AddReference('PresentationCore'); clr.AddReference('WindowsBase')
    from System.Windows.Markup import XamlReader
    from System.Windows.Interop import WindowInteropHelper
    w=XamlReader.Parse(XAML); WindowInteropHelper(w).Owner=uiapp.MainWindowHandle
    c=lambda n:w.FindName(n)
    def choices(name,values,labels=None):
        box=c(name)
        for label in labels if labels is not None else values: box.Items.Add(label)
        box.SelectedIndex=0 if values else -1
        return values
    def selected(name,values,required=True):
        i=c(name).SelectedIndex
        if 0<=i<len(values): return values[i]
        if required: raise ValueError('Select '+name+' from the active document')
        return None
    modes=choices('Mode',['frames_existing'] if existing else ['roof','roof_and_frames'],['Frame selected existing roof'] if existing else ['Architectural roof only','Roof and primary trusses'])
    reps=choices('Representation',['native_footprint','geometric_solid'],['Native flat / single-slope footprint','Geometric solid (DirectShape fallback)'])
    patterns=choices('Pattern',['Pratt','Howe','Warren with verticals'])
    levels=sorted(list(db.FilteredElementCollector(doc).OfClass(db.Level)),key=lambda e:e.ProjectElevation)
    choices('Level',levels,[_element_label(db,e) for e in levels])
    roofs=sorted(list(db.FilteredElementCollector(doc).OfClass(db.RoofType)),key=lambda e:_element_label(db,e))
    choices('RoofType',roofs,[_element_label(db,e) for e in roofs])
    if not roofs: c('Representation').SelectedIndex=1
    materials=[None]+sorted(list(db.FilteredElementCollector(doc).OfClass(db.Material)),key=lambda e:_element_label(db,e))
    choices('Material',materials,['By category']+[_element_label(db,e) for e in materials[1:]])
    choices('PanelMaterial',materials,['By category']+[_element_label(db,e) for e in materials[1:]])
    choices('AssemblyMaterials',materials[1:],['%d | %s'%(i+1,_element_label(db,e)) for i,e in enumerate(materials[1:])])
    types=sorted(list(db.FilteredElementCollector(doc).OfClass(db.FamilySymbol).OfCategory(db.BuiltInCategory.OST_StructuralFraming)),key=lambda e:_element_label(db,e))
    column_types=sorted(list(db.FilteredElementCollector(doc).OfClass(db.FamilySymbol).OfCategory(db.BuiltInCategory.OST_StructuralColumns)),key=lambda e:_element_label(db,e))
    choices('ColumnType',column_types,[_element_label(db,e) for e in column_types])
    roles={'top':'TopType','bottom':'BottomType','vertical':'VerticalType','diagonal':'DiagonalType'}
    for control in list(roles.values())+['PurlinType','SupplementalType']: choices(control,types,[_element_label(db,e) for e in types])
    template_ids=sorted(TEMPLATES)
    choices('ConnectionTemplate',template_ids,[k+' | '+TEMPLATES[k][0]+' | '+TEMPLATES[k][1] for k in template_ids])
    connections=[None]
    try:
        connections+=sorted([e for e in db.FilteredElementCollector(doc).OfClass(db.Structure.StructuralConnectionHandlerType) if e.IsDetailed()],key=lambda e:_element_label(db,e))
    except Exception: pass  # No optional detailed connection service; main geometry remains available.
    choices('ConnectionType',connections,['No connection']+[_element_label(db,e) for e in connections[1:]])
    c('Supports').Text=support_text
    if patch is not None: c('Vertices').Text=_vertices_text(patch)
    if existing:
        c('Vertices').IsReadOnly=True; c('Fillets').IsEnabled=False; c('Representation').IsEnabled=False
        c('SlopeRows').IsEnabled=False; c('EdgeRows').IsEnabled=False
        c('AssemblyRows').IsEnabled=False; c('AssemblyMaterials').IsEnabled=False
        c('RoofType').IsEnabled=False; c('Material').IsEnabled=False; c('ClerestoryEdges').IsEnabled=False
        c('ThicknessValue').Text='%.9f'%existing_thickness; c('ThicknessValue').IsReadOnly=True
        c('TypeHint').Text='Thickness measured from selected existing roof top and underside planes.'
    else:
        def type_hint(sender,event):
            try:
                typ=selected('RoofType',roofs); cs=typ.GetCompoundStructure()
                if cs is None: raise ValueError()
                from tectra_roof.contracts.geometry import feet_to_metres
                c('TypeHint').Text='Type normal width %.4f m; vertical width = normal width / cos(slope).'%feet_to_metres(cs.GetWidth())
            except Exception: c('TypeHint').Text='Roof type thickness unavailable; native geometry is verified on generation.'
        c('RoofType').SelectionChanged+=type_hint; type_hint(None,None)
    state={'preview_key':None,'result':None}
    def read():
        mode=selected('Mode',modes); rep=selected('Representation',reps)
        patches=(patch,) if existing else _fillets(apply_elevations(parse_patches(c('Vertices').Text),c('SlopeRows').Text,c('EdgeRows').Text),c('Fillets').Text)
        supports=() if mode=='roof' else parse_supports(c('Supports').Text,len(patches))
        connection_joint=tuple(int(x)-1 for x in c('ConnectionJoint').Text.split(',')) if c('ConnectionJoint').Text.strip() else None
        connection_type=selected('ConnectionType',connections,False)
        if (connection_joint is None)!=(connection_type is None): raise ValueError('Choose both a joint and a compatible detailed connection type, or neither')
        plan=DesignPlan(patches,mode,rep,float(c('ThicknessValue').Text),float(c('Clearance').Text),
            supports,bool(c('SupportConfirm').IsChecked),float(c('Angle').Text),float(c('Spacing').Text),
            int(c('Panels').Text),float(c('BottomMin').Text),float(c('DepthMin').Text),selected('Pattern',patterns),
            purlin_spacing=float(c('PurlinSpacing').Text) if c('PurlinEnabled').IsChecked else None,
            purlin_rise=float(c('PurlinRise').Text),
            clerestory_pairs=[tuple(int(v)-1 for v in row.split(',')) for row in c('ClerestoryEdges').Text.splitlines() if row.strip()],
            panel_thickness=float(c('PanelThickness').Text),panel_clearance=float(c('PanelClearance').Text),
            overhang_confirmed=bool(c('OverhangConfirm').IsChecked),section_rotation_deg=float(c('SectionRotation').Text),
            physical_min_z=float(c('PhysicalMinZ').Text) if c('PhysicalMinZ').Text.strip() else None,connection_joint=connection_joint,
            edge_ties=bool(c('EdgeTies').IsChecked),bracing_bays=parse_bays(c('BracingBays').Text,len(patches)) if c('BracingBays').Text.strip() else (),
            assembly_layers=parse_layer_rows(c('AssemblyRows').Text,[e.UniqueId for e in materials[1:]]),
            column_base_z=float(c('ColumnBase').Text) if c('ColumnsEnabled').IsChecked else None,columns_confirmed=bool(c('ColumnsEnabled').IsChecked),connection_template=selected('ConnectionTemplate',template_ids))
        symbols={} if not plan.member_count else dict((role,selected(control,types)) for role,control in roles.items())
        if plan.secondary_by_patch: symbols['purlin']=selected('PurlinType',types)
        if plan.column_count: symbols['column']=selected('ColumnType',column_types)
        for role in set(e.member.role for ms in plan.supplemental_by_patch for e in ms): symbols[role]=selected('SupplementalType',types)
        level=selected('Level',levels); roof_type=selected('RoofType',roofs) if mode!='frames_existing' and rep=='native_footprint' else None
        mat=selected('Material',materials,False); mat_id=mat.Id if mat is not None else db.ElementId.InvalidElementId
        panel_mat=selected('PanelMaterial',materials,False); panel_mat_id=panel_mat.Id if panel_mat is not None else db.ElementId.InvalidElementId
        key=json.dumps(plan.to_dict(),sort_keys=True)+str(level.UniqueId)+str(roof_type.UniqueId if roof_type is not None else '')+str(mat_id)+str(panel_mat_id)+str(sorted((role,sym.UniqueId) for role,sym in symbols.items()))
        key+=str(connection_type.UniqueId if connection_type is not None else '')
        return plan,level,symbols,roof_type,mat_id,panel_mat_id,connection_type,key
    def preview(sender,event):
        state['preview_key']=None; c('GenerateButton').IsEnabled=False
        try:
            plan,level,symbols,roof_type,mat,panel_mat,connection_type,key=read()
            # Native preflight before write: every requested centerline and surface
            # edge must exceed Revit's actual short-curve tolerance.
            tol=doc.Application.ShortCurveTolerance*0.3048
            for p in plan.patches:
                if any(s.length()<=tol for s in p.surface.boundary.segments): raise ValueError('Boundary edge below Revit short-curve tolerance')
            all_frames=_preview(plan,c('PlanCanvas'),c('SectionCanvas'))
            if any(difference(m.start,m.end).magnitude()<=tol for f in all_frames for m in f.members):
                raise ValueError('Framing member below Revit short-curve tolerance')
            if any(difference(e.member.start,e.member.end).magnitude()<=tol for ms in plan.secondary_by_patch for e in ms):
                raise ValueError('Purlin below Revit short-curve tolerance')
            if any(panel.thickness<=tol or any(difference(a,b).magnitude()<=tol for a,b in zip(panel.points,panel.points[1:]+panel.points[:1])) for panel in plan.panels):
                raise ValueError('Clerestory geometry below Revit short-curve tolerance')
            span=[f.support_span[1]-f.support_span[0] for f in all_frames]
            msg='%d patch(es), %.2f m2 plan area; %d frame(s), %d native framing members.'%(len(plan.patches),sum(p.area for p in plan.patches),len(all_frames),plan.member_count)
            if span: msg+=' Supported spans %.2f to %.2f m.'%(min(span),max(span))
            msg+=' %d purlins; %d explicit vertical columns; %d conceptual clerestory panels.'%(sum(len(ms) for ms in plan.secondary_by_patch),plan.column_count,len(plan.panels))
            for row in layout_metrics(plan):
                actual='single frame' if row['max_achieved_m'] is None else ('%.2f m'%row['max_achieved_m'])
                msg+='\nPatch %d: target %.2f m; achieved maximum %s; first/last support setbacks %.2f/%.2f m. Unframed along-span overhang %.2f m; outside support range %.2f m.'%(row['patch'],row['target_m'],actual,row['first_support_setback_m'],row['last_support_setback_m'],row['unframed_overhang_along_frame_m'],row['outside_common_support_range_m'])
            msg+='\nEdge labels = patch:edge after fillets. Elevation overrides use the pre-fillet edge indices.'
            if plan.connection_joint is not None:
                joint=template_members(plan,plan.connection_joint,plan.connection_template)
                msg+='\nSelected detailed joint '+joint['template']+': '+', '.join(joint['roles'])+'; actual type compatibility checked on native generation.'
            takeoff=quantities(plan)
            msg+='\nRoof surface %.2f m2; clerestory face %.2f m2; framing centerline %.2f m.'%(takeoff['roof_surface_m2'],takeoff['clerestory_face_m2'],takeoff['total_centerline_m'])
            for role,row in sorted(takeoff['roles'].items()):
                msg+='\n%s: %d / %.2f m'%(role,row['count'],row['centerline_m'])
            for row in takeoff['assembly_layers']:
                msg+='\n%s: offset %.3f m; thickness %.3f m; volume %.3f m3'%(row['name'],row['vertical_offset_m'],row['vertical_thickness_m'],row['volume_m3'])
            msg+='\nGeometric quantities only; no fabrication lengths or structural sizing. Roof layers are continuous solids, not panel/clip manufacturing geometry.'
            msg+='\nRoof modes: '+', '.join('planar' if p.is_planar else 'segmented' for p in plan.patches)
            msg+='\nNative write will check actual section rotation, profile/roof intersections and optional minimum profile elevation. No structural calculation, verified bearing or connections. No source elements modified.'
            c('Summary').Text=msg; c('Status').Text='Validated geometry. Review both previews before creation.'
            state['preview_key']=key; c('GenerateButton').IsEnabled=True
        except ValueError as e: c('Status').Text=str(e); c('PlanCanvas').Children.Clear(); c('SectionCanvas').Children.Clear()
        except Exception: c('Status').Text='Preview failed safely; no model changes.'; c('PlanCanvas').Children.Clear(); c('SectionCanvas').Children.Clear()
    def generate(sender,event):
        try:
            plan,level,symbols,roof_type,mat,panel_mat,connection_type,key=read()
            if key!=state['preview_key']: raise ValueError('Inputs changed; validate and preview again')
            require_overhang_ack(plan)
            state['result']=(plan,level,symbols,roof_type,mat,panel_mat,connection_type); w.DialogResult=True
        except ValueError as e: c('Status').Text=str(e); c('GenerateButton').IsEnabled=False
        except Exception: c('Status').Text='Creation inputs could not be verified.'; c('GenerateButton').IsEnabled=False
    c('PreviewButton').Click+=preview; c('GenerateButton').Click+=generate
    w.ShowDialog()
    return state['result']

def launch(uiapp,local):
    from Autodesk.Revit import DB
    from Autodesk.Revit.UI.Selection import ObjectType
    from Autodesk.Revit.Exceptions import OperationCanceledException
    from pyrevit import forms
    uidoc=uiapp.ActiveUIDocument
    if uidoc is None: raise ValueError('Open a project document first')
    doc=uidoc.Document
    if not doc.IsValidObject or doc.IsFamilyDocument or doc.IsReadOnly or doc.IsModifiable: raise ValueError('Writable Revit project required')
    guard=OperationGuard(local); guard.check()
    inputs=['Enter boundary coordinates','Pick corner points in active work plane','Select closed model lines','Select existing floor top face','Frame existing roof top face','Frame owned TECTRA geometric roof','Validate / export owned system schedule','Create owned system section','Delete verified owned system','Create independent primary / transfer beams','Edit verified independent beams','Connect owned primary beam to column (C15)','Connect owned transfer beam to support (C16)','Connect another beam system to shared column (C17)','Inspect existing foundation and steel base plate (C05)','Generate horizontal steel base plate (C05)','Create model detail of owned C05 base plate']
    method=forms.SelectFromList.show(inputs,title='TECTRA | Roof input',button_name='Continue',multiselect=False)
    if not method: return None
    patch=None; existing=False; thickness=None; source_ref=None; source_id=None; owned=False
    tid=threading.current_thread().ident
    def context():
        current=uiapp.ActiveUIDocument
        return threading.current_thread().ident==tid and doc.IsValidObject and current is not None and current.Document.Equals(doc)
    writer=RevitWriter(doc,DB,context)
    try:
        if method==inputs[16]:
            plate=doc.GetElement(uidoc.Selection.PickObject(ObjectType.Element,'Select generated C05 base plate').ElementId)
            choice=forms.SelectFromList.show(['1:5','1:10'],title='C05 detail scale',multiselect=False)
            if not choice: return None
            if not context(): raise RuntimeError('Active project changed')
            guard.begin()
            try: vid=writer.create_base_detail(plate,int(choice.split(':')[1]))
            except BaseException:
                guard.finish(safe_rollback_observed(writer.adapter))
                raise
            guard.finish(True)
            uidoc.RequestViewChange(doc.GetElement(vid))
            return 'C05 model detail: '+doc.GetElement(vid).Name
        if method==inputs[15]:
            col,foundation,pattern=[doc.GetElement(uidoc.Selection.PickObject(ObjectType.Element,prompt).ElementId)
                                  for prompt in ('Select owned column','Select supporting foundation','Select rectangular native reference plate with required dimensions')]
            preview=writer.preview_base_plate(col,foundation,pattern)
            if preview['existing']: return 'Compatible base plate already present: '+preview['existing']
            values=tuple(preview['size'])+(preview['lo'][2],)
            if not forms.alert('C05: %.4f x %.4f x %.4f m at elevation %.4f m. Create one plate?'%values,
                               title='Base plate preview',yes=True,no=True): return None
            if not context(): raise RuntimeError('Active project changed')
            guard.begin()
            try: uid=writer.generate_base_plate(col,foundation,pattern,preview)
            except BaseException:
                guard.finish(safe_rollback_observed(writer.adapter))
                raise
            guard.finish(True)
            return 'C05 base plate: '+uid
        if method==inputs[14]:
            members=[doc.GetElement(uidoc.Selection.PickObject(ObjectType.Element,prompt).ElementId)
                     for prompt in ('Select owned structural column','Select existing native steel base plate','Select structural foundation')]
            base=writer.inspect_column_base(*members)
            return ('C05 existing base: foundation %s, plate %s, column %s. Lower seat %.6f m2; '
                    'upper seat %.6f m2; plate thickness %.4f m. Capacity unverified.' %
                    (base['foundation_uid'],base['plate_uid'],base['column']['uid'],base['lower_seat']['seat_patch_m2'],
                     base['upper_seat']['seat_patch_m2'],base['plate_thickness_m']))
        if method in inputs[11:14]:
            template=('C15','C16','C17')[inputs[11:].index(method)]
            first=doc.GetElement(uidoc.Selection.PickObject(ObjectType.Element,'Select first owned steel member').ElementId)
            second=doc.GetElement(uidoc.Selection.PickObject(ObjectType.Element,'Select second owned steel member').ElementId)
            rows,contact=writer.preview_independent_connection(template,first,second)
            types=sorted([e for e in DB.FilteredElementCollector(doc).OfClass(DB.Structure.StructuralConnectionHandlerType) if e.IsDetailed()],key=lambda e:_element_label(DB,e))
            if not types: raise ValueError('Load a compatible detailed native connection type first')
            labels=[('%d | '%(i+1))+_element_label(DB,e) for i,e in enumerate(types)]
            choice=forms.SelectFromList.show(labels,title='Choose compatible detailed connection type',multiselect=False)
            if not choice: return None
            if not forms.alert('%s: horizontal seat patch %.6f m2. Source geometry/parameters must remain unchanged or the transaction rolls back. No bearing or connection capacity is certified. Continue?'%(template,contact['seat_patch_m2']),title='Confirm owned connection',yes=True,no=True): return None
            if not context(): raise RuntimeError('Active project changed')
            guard.begin()
            try: result=writer.create_independent_connection(template,first,second,types[labels.index(choice)],rows)
            except BaseException:
                try: guard.finish(safe_rollback_observed(writer.adapter))
                except Exception: pass
                raise
            guard.finish(True)
            return 'Created one owned detailed native connection. Source systems protected; engineering capacity unverified.'
        if method in inputs[9:11]:
            symbols=sorted(list(DB.FilteredElementCollector(doc).OfClass(DB.FamilySymbol).OfCategory(DB.BuiltInCategory.OST_StructuralFraming)),key=lambda e:_element_label(DB,e))
            if not symbols: raise ValueError('Load a structural framing family type first')
            labels=[('%d | '%(i+1))+_element_label(DB,e) for i,e in enumerate(symbols)]
            label='Rows: role; start X,Y,Z; end X,Y,Z; type number; rotation degrees. Coordinates in metres.\\nRoles: '+', '.join(ROLES)+'\\nTypes:\\n'+'\\n'.join(labels)
            prior=None; level=None; initial=''
            if method==inputs[10]:
                ref=uidoc.Selection.PickObject(ObjectType.Element,'Select an independent TECTRA beam')
                prior=doc.GetElement(ref.ElementId)
                storage,record,elements,observations,rows,refs=writer._system_audit(prior)
                if record.get('plan',{}).get('mode')!='independent_beams': raise ValueError('Select an independent beam system')
                if refs or any(x['status']!='verified' for x in rows): raise ValueError('Editing blocked by manual changes or dependent owned systems')
                indices=dict((e.UniqueId,i+1) for i,e in enumerate(symbols))
                initial='\\n'.join('%s; %s; %s; %d; %s'%(row['role'],','.join(str(v) for v in row['start']),','.join(str(v) for v in row['end']),indices[row['symbol_unique_id']],row['rotation_deg']) for row in record['plan']['beams'])
            else:
                levels=sorted(list(DB.FilteredElementCollector(doc).OfClass(DB.Level)),key=lambda e:e.ProjectElevation)
                level_labels=[_element_label(DB,e) for e in levels]
                choice=forms.SelectFromList.show(level_labels,title='Reference level',multiselect=False)
                if not choice: return None
                level=levels[level_labels.index(choice)]
            # WPF multiline text input; type choices use actual project IDs.
            import clr
            clr.AddReference('PresentationFramework'); clr.AddReference('PresentationCore'); clr.AddReference('WindowsBase')
            from System.Windows.Markup import XamlReader
            window=XamlReader.Parse(r'<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation" xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml" Title="TECTRA | Independent steel framing" Width="760" Height="610" WindowStartupLocation="CenterScreen"><DockPanel Margin="16"><TextBox x:Name="Hint" DockPanel.Dock="Top" IsReadOnly="True" Height="180" TextWrapping="Wrap" VerticalScrollBarVisibility="Auto"/><Button x:Name="Accept" DockPanel.Dock="Bottom" Margin="4" Content="Validate framing inputs"/><TextBox x:Name="Rows" AcceptsReturn="True" VerticalScrollBarVisibility="Auto" TextWrapping="Wrap"/></DockPanel></Window>')
            window.FindName('Hint').Text=label; window.FindName('Rows').Text=initial
            state={'entries':None}
            def validate(sender,event):
                try:
                    state['entries']=parse_beams(window.FindName('Rows').Text,[s.UniqueId for s in symbols])
                    window.DialogResult=True
                except ValueError as ex: forms.alert(str(ex),title='Invalid beam input')
            window.FindName('Accept').Click+=validate; window.ShowDialog()
            entries=state['entries']
            if entries is None: return None
            if not forms.alert('Apply %d explicitly defined native beams? No bearing, load or connection capacity is certified. Existing unrelated members are preserved.'%len(entries),title='Confirm independent framing',yes=True,no=True): return None
            if not context(): raise RuntimeError('Active project changed')
            guard.begin()
            try:
                result=writer.edit_independent_beams(prior,entries) if prior is not None else writer.generate_independent_beams(entries,level)
            except BaseException:
                try: guard.finish(safe_rollback_observed(writer.adapter))
                except Exception: pass
                raise
            guard.finish(True)
            return 'Updated %d owned beams in place.'%result if prior is not None else 'Created %d independent native framing elements.'%len(result)
        if method in inputs[6:9]:
            ref=uidoc.Selection.PickObject(ObjectType.Element,'Select one TECTRA-owned generated component')
            element=doc.GetElement(ref.ElementId)
            rows,refs=writer.audit_schedule(element)
            msg='%d owned elements; %d verified, %d changed or unverified; %d external owned dependencies.'%(len(rows),sum(r['audit_status']=='verified' for r in rows),sum(r['audit_status']!='verified' for r in rows),refs)
            if method==inputs[6]:
                if not forms.alert(msg+' Export actual element type and location-length schedule as CSV?',title='TECTRA | System audit',yes=True,no=True): return msg
                path=forms.save_file(file_ext='csv',default_name='TECTRA-owned-system.csv')
                if not path: return None
                if os.path.exists(path): raise ValueError('Choose a new CSV filename; existing files are not overwritten')
                import io
                # Exclusive creation; no implicit overwrite or model changes.
                fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL)
                try:
                    with io.open(fd,'w',encoding='utf-8-sig',closefd=True) as f: f.write(schedule_csv(rows))
                except BaseException:
                    try: os.remove(path)
                    except OSError: pass
                    raise
                return msg+' Actual schedule exported.'
            if method==inputs[7]:
                choice=forms.SelectFromList.show(['1:50','1:20','1:10','1:5'],title='TECTRA | Overall native section',multiselect=False)
                if not choice: return None
                if not forms.alert(msg+' Create an overall native section? Not a construction-approved drawing.',title='Confirm section',yes=True,no=True): return None
                operation=lambda:writer.create_system_section(element,int(choice.split(':')[1]))
            else:
                if not forms.alert(msg+' Delete this exact verified system only? Any unexpected dependent deletion rolls back.',title='Confirm owned system deletion',yes=True,no=True): return None
                operation=lambda:writer.delete_system(element)
            guard.begin()
            try: result=operation()
            except BaseException:
                try: guard.finish(safe_rollback_observed(writer.adapter))
                except Exception: pass
                raise
            guard.finish(True)
            return 'Native section created (scale and ownership checked).' if method==inputs[7] else 'Deleted %d verified owned elements.'%result
        if method==inputs[1]:
            points=[]
            while len(points)<256:
                try: points.append(from_xyz(uidoc.Selection.PickPoint('Pick corner; Esc finishes the boundary')))
                except OperationCanceledException: break
            if len(points)<3: return None
            from tectra_roof.modules.roof_design import RoofPatch
            patch=RoofPatch(points)
        elif method==inputs[2]:
            patch=_read_model_edges(DB,doc,uidoc.Selection.PickObjects(ObjectType.Element,'Select straight model lines of one closed loop'))
        elif method in (inputs[3],inputs[4]):
            source_ref=uidoc.Selection.PickObject(ObjectType.Face,'Select one upward planar face')
            source=doc.GetElement(source_ref.ElementId); existing=method==inputs[4]
            if not isinstance(source,DB.RoofBase if existing else DB.Floor): raise ValueError('Incorrect source element type')
            patch=patch_from_face(DB,source.GetGeometryObjectFromReference(source_ref)); source_id=source.UniqueId
            if existing: thickness=roof_vertical_thickness(DB,source,patch)
        elif method==inputs[5]:
            source_ref=uidoc.Selection.PickObject(ObjectType.Element,'Select an owned TECTRA geometric roof')
            source=doc.GetElement(source_ref.ElementId)
            patch,thickness,sid,cid=writer.read_owned_roof(source)
            existing=True; owned=True; source_id=source.UniqueId
        support_text=''
        if forms.alert('Optionally select two existing straight model lines or framing centerlines for intended supports of patch 1?',title='TECTRA | Supports',yes=True,no=True):
            refs=uidoc.Selection.PickObjects(ObjectType.Element,'Select exactly two straight support lines')
            if len(refs)!=2: raise ValueError('Exactly two support lines required')
            support_text='\n'.join('1; '+'; '.join(','.join('%.9f'%v for v in p.xyz()) for p in _picked_support(DB,doc,ref)) for ref in refs)
    except OperationCanceledException: return None
    result=show_dialog(uiapp,DB,doc,patch,existing,thickness,support_text)
    if result is None: return None
    plan,level,symbols,roof_type,material,panel_material,connection_type=result
    if not forms.alert('Create %d roof element(s), %d structural framing instance(s) %d explicit vertical columns and %d conceptual clerestory panels? Existing source elements will not be edited. This is not a structural adequacy assessment.'%(0 if existing else len(plan.patches),plan.member_count,plan.column_count,len(plan.panels)),title='Confirm TECTRA generation',yes=True,no=True): return None
    if context() is not True: raise RuntimeError('Active project changed during preview')
    if existing:
        source=doc.GetElement(source_ref.ElementId)
        if source is None or source.UniqueId!=source_id: raise RuntimeError('Existing roof changed during preview')
        if owned:
            actual,actual_thickness,actual_sid,actual_cid=writer.read_owned_roof(source)
            if actual.to_dict()!=patch.to_dict() or (actual_sid,actual_cid)!=(sid,cid):
                raise RuntimeError('Owned roof geometry or identity changed during preview')
        else:
            actual=patch_from_face(DB,source.GetGeometryObjectFromReference(source_ref))
            actual_thickness=roof_vertical_thickness(DB,source,actual)
            if not _same_points(actual.points,patch.points): raise RuntimeError('Existing roof geometry changed during preview')
        if abs(actual_thickness-thickness)>.0001: raise RuntimeError('Existing roof thickness changed during preview')
    guard.begin()
    try: ids=writer.generate(plan,level,symbols,roof_type,material,source_id,panel_material,connection_type)
    except BaseException:
        try: guard.finish(safe_rollback_observed(writer.adapter))
        except Exception: pass  # Preserve original error and retain unresolved sentinel.
        raise
    guard.finish(True)
    return 'Created and verified %d model elements. Native geometry and profile checks completed; any optional detailed joint is native but not engineered. Bearing and connection resistance are unverified. Structural adequacy requires engineer verification.'%len(ids)

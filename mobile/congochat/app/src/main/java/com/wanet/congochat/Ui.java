package com.wanet.congochat;

import android.app.Activity;
import android.graphics.*;
import android.graphics.drawable.GradientDrawable;
import android.os.Build;
import android.view.*;
import android.widget.*;
import java.util.List;

final class Ui {
 static final int GREEN=Color.rgb(0,128,105),INK=Color.rgb(20,35,30),MUTED=Color.rgb(109,123,116),PALE=Color.rgb(230,245,237);
 static boolean isDark(android.content.Context c){return (c.getResources().getConfiguration().uiMode&android.content.res.Configuration.UI_MODE_NIGHT_MASK)==android.content.res.Configuration.UI_MODE_NIGHT_YES;}
 static int canvas(android.content.Context c){return isDark(c)?Color.rgb(9,15,18):Color.rgb(247,248,247);}
 static int surface(android.content.Context c){return isDark(c)?Color.rgb(18,27,31):Color.WHITE;}
 static int primary(android.content.Context c){return isDark(c)?Color.rgb(245,248,249):Color.rgb(20,29,33);}
 static int secondary(android.content.Context c){return isDark(c)?Color.rgb(166,179,185):Color.rgb(102,119,129);}
 static int soft(android.content.Context c){return isDark(c)?Color.rgb(26,39,42):Color.rgb(239,244,241);}
 static void darkBars(Activity a,View root){a.getWindow().setStatusBarColor(Color.TRANSPARENT);a.getWindow().setNavigationBarColor(Color.rgb(8,13,18));root.setSystemUiVisibility(root.getSystemUiVisibility()&~(View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR|View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR));}
 static int dp(android.content.Context c,float n){return Math.round(n*c.getResources().getDisplayMetrics().density);}
 static GradientDrawable shape(android.content.Context c,int color,int radius){GradientDrawable d=new GradientDrawable();d.setColor(color);d.setCornerRadius(dp(c,radius));return d;}
 static void insets(Activity a,View root){
  a.getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
  boolean dark=isDark(a);a.getWindow().setStatusBarColor(Color.TRANSPARENT);a.getWindow().setNavigationBarColor(canvas(a));if(Build.VERSION.SDK_INT>=29){a.getWindow().setNavigationBarContrastEnforced(false);a.getWindow().setStatusBarContrastEnforced(false);}int bars=root.getSystemUiVisibility();bars=dark?(bars&~(View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR|View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR)):(bars|View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR|View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);root.setSystemUiVisibility(bars);
  if(Build.VERSION.SDK_INT>=30){
   a.getWindow().setDecorFitsSystemWindows(false);root.setFitsSystemWindows(false);
   root.setOnApplyWindowInsetsListener((v,i)->{apply(v,i);return WindowInsets.CONSUMED;});
   root.setWindowInsetsAnimationCallback(new WindowInsetsAnimation.Callback(WindowInsetsAnimation.Callback.DISPATCH_MODE_STOP){
    public WindowInsets onProgress(WindowInsets i,List<WindowInsetsAnimation> animations){apply(root,i);return i;}
   });root.requestApplyInsets();
  }else root.setFitsSystemWindows(true);
 }
 @android.annotation.TargetApi(30) static void apply(View v,WindowInsets i){android.graphics.Insets bars=i.getInsets(WindowInsets.Type.systemBars()|WindowInsets.Type.displayCutout());int bottom=Math.max(bars.bottom,i.getInsets(WindowInsets.Type.ime()).bottom);if(v.getPaddingBottom()!=bottom||v.getPaddingTop()!=bars.top)v.setPadding(bars.left,bars.top,bars.right,bottom);}
 static void styleButton(Button b,boolean dark){b.setAllCaps(false);b.setTextColor(dark?Color.WHITE:GREEN);b.setTextSize(13);b.setMinWidth(0);b.setMinimumWidth(0);b.setMinHeight(dp(b.getContext(),48));b.setPadding(dp(b.getContext(),8),dp(b.getContext(),6),dp(b.getContext(),8),dp(b.getContext(),6));b.setStateListAnimator(null);int color=dark?Color.rgb(35,49,44):PALE;b.setBackground(new android.graphics.drawable.RippleDrawable(android.content.res.ColorStateList.valueOf(dark?0x33ffffff:0x22008069),shape(b.getContext(),color,16),null));}
 static TextView text(android.content.Context c,String label,int size,int color){TextView t=new TextView(c);t.setText(label);t.setTextSize(size);t.setTextColor(color==INK?primary(c):color==MUTED?secondary(c):color);return t;}
 static LinearLayout col(android.content.Context c){LinearLayout l=new LinearLayout(c);l.setOrientation(LinearLayout.VERTICAL);return l;}
 static LinearLayout row(android.content.Context c){LinearLayout l=new LinearLayout(c);l.setGravity(Gravity.CENTER_VERTICAL);return l;}
 static Icon icon(android.content.Context c,String name,String description,Runnable action){Icon i=new Icon(c,name);i.setContentDescription(description);i.setBackground(shape(c,Color.TRANSPARENT,24));i.setOnClickListener(v->action.run());i.setLayoutParams(new LinearLayout.LayoutParams(dp(c,48),dp(c,48)));return i;}
 static final class Icon extends View {
  String name;int color;final Paint p=new Paint(Paint.ANTI_ALIAS_FLAG);
  Icon(android.content.Context c,String name){super(c);this.name=name;color=primary(c);setMinimumWidth(dp(c,44));setMinimumHeight(dp(c,44));setFocusable(true);}
  void tint(int color){this.color=color;invalidate();}
  void symbol(String name){this.name=name;invalidate();}
  void line(Canvas c,float... xy){Path path=new Path();path.moveTo(xy[0],xy[1]);for(int n=2;n<xy.length;n+=2)path.lineTo(xy[n],xy[n+1]);c.drawPath(path,p);}
  protected void onDraw(Canvas source){super.onDraw(source);Canvas c=source;c.save();float s=dp(getContext(),24)/24f;c.translate((getWidth()-24*s)/2,(getHeight()-24*s)/2);c.scale(s,s);p.setColor(color);p.setStyle(Paint.Style.STROKE);p.setStrokeWidth(1.8f);p.setStrokeCap(Paint.Cap.ROUND);p.setStrokeJoin(Paint.Join.ROUND);
   switch(name){
    case "chat":c.drawRoundRect(3,3,21,18,5,5,p);line(c,7,18,4,22,12,18);break;
    case "feed":c.drawRoundRect(3,2,21,22,3,3,p);line(c,7,6,17,6);c.drawRoundRect(7,10,17,16,1,1,p);line(c,7,19,14,19);break;
    case "status":c.drawArc(3,3,21,21,20,100,false,p);c.drawArc(3,3,21,21,140,100,false,p);c.drawArc(3,3,21,21,260,100,false,p);c.drawCircle(12,12,4,p);break;
    case "call":line(c,5,3,9,3,11,8,8,10,14,16,16,13,21,15,21,19);c.drawArc(3,3,21,21,90,90,false,p);break;
    case "callout":line(c,3,6,8,3,11,8,8,10,14,16,16,13,21,15,21,19);line(c,14,4,21,4,21,11);line(c,21,4,14,11);break;
    case "callin":line(c,3,6,8,3,11,8,8,10,14,16,16,13,21,15,21,19);line(c,4,13,4,20,11,20);line(c,4,20,11,13);break;
    case "missed":line(c,3,6,8,3,11,8,8,10,14,16,16,13,21,15,21,19);line(c,16,3,22,9);line(c,22,3,16,9);break;
    case "phonecall":line(c,4,4,8,3,11,8,8,10,14,16,16,13,21,15,21,19);break;
    case "end":c.drawArc(2,7,22,23,205,130,false,p);line(c,3,12,3,17,7,17,8,11);line(c,16,11,17,17,21,17,21,12);break;
    case "back":line(c,14,5,7,12,14,19);break;
    case "send":line(c,3,4,22,12,3,20,6,12,3,4);line(c,6,12,15,12);break;
    case "attach":c.save();c.rotate(35,12,12);c.drawRoundRect(6,2,18,22,6,6,p);line(c,10,7,10,16);c.drawArc(10,14,14,18,0,180,false,p);line(c,14,16,14,5);c.restore();break;
    case "mic":c.drawRoundRect(9,2,15,15,3,3,p);c.drawArc(6,8,18,20,0,180,false,p);line(c,12,20,12,23);break;
    case "mute":c.drawRoundRect(9,2,15,15,3,3,p);line(c,3,3,21,21);c.drawArc(6,8,18,20,30,150,false,p);break;
    case "speaker":line(c,3,9,7,9,12,5,12,19,7,15,3,15,3,9);c.drawArc(8,4,22,20,-60,120,false,p);break;
    case "more":p.setStyle(Paint.Style.FILL);for(int y=5;y<=19;y+=7)c.drawCircle(12,y,1.6f,p);break;
    case "plus":line(c,12,5,12,19);line(c,5,12,19,12);break;
    case "close":line(c,6,6,18,18);line(c,18,6,6,18);break;
    case "play":p.setStyle(Paint.Style.FILL);line(c,8,4,20,12,8,20,8,4);break;
    case "pause":p.setStyle(Paint.Style.FILL);c.drawRoundRect(6,4,10,20,1,1,p);c.drawRoundRect(14,4,18,20,1,1,p);break;
    case "download":line(c,12,3,12,16);line(c,7,11,12,16,17,11);line(c,4,18,4,21,20,21,20,18);break;
    case "image":c.drawRoundRect(3,3,21,21,3,3,p);c.drawCircle(8,8,2,p);line(c,3,18,10,12,14,16,17,12,21,17);break;
    case "video":c.drawRoundRect(2,5,16,19,3,3,p);line(c,16,9,22,6,22,18,16,15);break;
    case "file":line(c,5,2,15,2,20,7,20,22,5,22,5,2);line(c,15,2,15,7,20,7);line(c,9,12,16,12);line(c,9,16,16,16);break;
    case "person":c.drawCircle(12,7,4,p);c.drawArc(3,13,21,29,180,180,false,p);break;
    case "lock":c.drawRoundRect(5,10,19,22,3,3,p);c.drawArc(8,2,16,16,180,180,false,p);line(c,8,9,8,10);line(c,16,9,16,10);c.drawCircle(12,16,1,p);break;
    case "check":line(c,4,12,10,18,21,6);break;
    case "trash":line(c,4,6,20,6);line(c,8,6,8,3,16,3,16,6);line(c,6,6,7,21,17,21,18,6);line(c,10,10,10,17);line(c,14,10,14,17);break;
    default:c.drawCircle(12,12,8,p);
   }c.restore();
  }
 }
}

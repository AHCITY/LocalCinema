import tv.localcinema.VideoGeometry;
import tv.localcinema.SeekGesture;

public class GeometryChecks {
    public static void main(String[] args){int checks=0;int[][] screens={{1280,720},{1920,1080},{720,1280},{640,480},{2560,1080}};int[][] videos={{1920,1080},{640,480},{1080,1920},{2520,1080},{0,0}};
        for(int[] screen:screens)for(int[] video:videos)for(String mode:new String[]{"auto","fit","crop","stretch"})for(int api:new int[]{14,19,21,22,23}){int[] b=VideoGeometry.bounds(screen[0],screen[1],video[0],video[1],mode,api);if(b[0]<1||b[1]<1||(!mode.equals("crop")&&!mode.equals("auto")&&(b[0]>screen[0]||b[1]>screen[1])))throw new AssertionError("Out of bounds");if((mode.equals("auto")||mode.equals("fit")||mode.equals("crop"))&&video[0]>0){double expected=video[0]/(double)video[1];if(Math.abs(b[0]/(double)b[1]-expected)>.01)throw new AssertionError("Aspect ratio changed");}else if(b[0]!=screen[0]||b[1]!=screen[1])throw new AssertionError("Fill did not occupy viewport");if(mode.equals("crop")&&(b[0]<screen[0]||b[1]<screen[1]))throw new AssertionError("Crop did not cover viewport");checks++;}
        int[] almost=VideoGeometry.bounds(1280,720,1920,1120,"auto",21);
        if(almost[0]<1280||almost[1]<720||almost[1]>767)throw new AssertionError("Auto should fill near-matching aspect within crop budget");
        SeekGesture seek=new SeekGesture();
        if(seek.step(1,100,100,0)!=1||seek.step(1,100,100,0)!=0||seek.step(1,100,101,1)!=0||seek.step(1,100,1200,4)!=2||seek.step(1,100,7600,20)!=30)throw new AssertionError("Accelerated seek/dedup failed");
        seek.release();if(seek.step(-1,8000,8000,0)!=-1)throw new AssertionError("Release did not reset seek");
        System.out.println(checks+" geometry cases passed");
    }
}

import { useState, type ReactNode } from "react";
import { ArrowUpRight, Ellipsis, NotebookText, RotateCw, Share, Trash2 } from "lucide-react";
import { Sheet, SheetOption, useDesktop } from "../../components/kit";
import { Button } from "../../components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from "../../components/ui/dropdown-menu";

export type MenuAction = { key: string; label: string; icon: ReactNode; danger?: boolean; href?: string; run?: () => void };

export const menuIcons = {
  open: <ArrowUpRight />, share: <Share />, notes: <NotebookText />, retry: <RotateCw />, delete: <Trash2 />,
};

/** The ••• menu: a bottom sheet on touch screens, a dropdown attached to the button on desktop. */
export function ItemMenu({ actions }: { actions: MenuAction[] }) {
  const desktop = useDesktop();
  const [open, setOpen] = useState(false);
  const trigger = (
    <Button variant="ghost" size="icon" aria-label="More" className="iconbtn text-foreground/80" onClick={desktop ? undefined : () => setOpen(true)}>
      <Ellipsis />
    </Button>
  );
  if (desktop) {
    return (
      <DropdownMenu modal={false}>
        <DropdownMenuTrigger asChild>{trigger}</DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="min-w-56 rounded-xl p-1.5 shadow-float">
          {actions.map((a, i) => (
            <div key={a.key}>
              {a.danger && i > 0 && <DropdownMenuSeparator />}
              <DropdownMenuItem variant={a.danger ? "destructive" : "default"} className="h-10 gap-3 rounded-lg px-2.5 text-[14.5px] font-medium [&_svg]:size-[18px]!"
                asChild={!!a.href} onSelect={a.href ? undefined : () => a.run?.()}>
                {a.href ? <a href={a.href} target="_blank" rel="noreferrer" onClick={a.run}>{a.icon}{a.label}</a> : <>{a.icon}{a.label}</>}
              </DropdownMenuItem>
            </div>
          ))}
        </DropdownMenuContent>
      </DropdownMenu>
    );
  }
  return (
    <>
      {trigger}
      {open && (
        <Sheet onClose={() => setOpen(false)} label="Item options">
          {actions.map((a) => a.href ? (
            <a key={a.key} className="opt" href={a.href} target="_blank" rel="noreferrer" onClick={() => { a.run?.(); setOpen(false); }}>
              {a.icon}<span className="min-w-0 flex-1 truncate">{a.label}</span>
            </a>
          ) : (
            <SheetOption key={a.key} icon={a.icon} danger={a.danger} onClick={() => { setOpen(false); a.run?.(); }}>{a.label}</SheetOption>
          ))}
        </Sheet>
      )}
    </>
  );
}

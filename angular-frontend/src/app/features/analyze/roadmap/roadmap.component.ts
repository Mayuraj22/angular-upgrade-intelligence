import { Component, input } from '@angular/core';
import { RoadmapStep } from '../analyze.models';

@Component({
  selector: 'app-roadmap',
  standalone: true,
  templateUrl: './roadmap.component.html',
  styleUrl: './roadmap.component.css',
})
export class RoadmapComponent {
  steps = input.required<RoadmapStep[]>();
}
